import asyncio
from types import SimpleNamespace

from budgets import tool_turn_budget
from mcp_runtime.errors import MCPToolPolicyError
from mcp_runtime.factory import build_tools_for_agent
from mcp_runtime.policy import build_kubernetes_execution_policy, validate_tool_call
from mcp_runtime.providers.kubernetes import (
    KUBERNETES_ANALYSIS_TOOL_NAMES,
    KUBERNETES_REMEDIATION_TOOL_NAMES,
)
from mcp_runtime.registry import (
    build_tool_registry,
)
from mcp_runtime.runtime import MCPToolRuntime
from mcp_runtime.shaping import MinimalResultShaper
from mcp_runtime.types import ToolCallContext, ToolInvocation


class _FakeTool:
    def __init__(self, name: str, description: str = ""):
        self.name = name
        self.description = description
        self.args_schema = None

    async def ainvoke(self, payload):
        return {"tool": self.name, "payload": payload}


def _context(*, remediate=False, namespace="app"):
    return SimpleNamespace(
        remediate=remediate,
        remediation_namespace=namespace if remediate else None,
        extracted_labels={
            "k8s_namespace_name": namespace,
            "k8s_deployment_name": "api",
            "k8s_pod_name": "api-123",
        },
        raw_alert={},
    )


def test_build_tool_registry_classifies_mutating_and_readonly_tools():
    registry = build_tool_registry(
        [
            _FakeTool("query_loki_logs"),
            _FakeTool("query_prometheus"),
            _FakeTool("pods_list"),
            _FakeTool("resources_delete"),
        ]
    )

    assert registry["query_loki_logs"].family == "loki"
    assert registry["query_prometheus"].family == "prometheus"
    assert registry["pods_list"].family == "kubernetes"
    assert registry["pods_list"].mutating is False
    assert registry["resources_delete"].mutating is True


def test_build_tools_for_agent_limits_log_agent_to_loki_only():
    tools = [
        _FakeTool("query_loki_logs", description="logs"),
        _FakeTool("query_prometheus", description="metrics"),
        _FakeTool("pods_list", description="pods"),
    ]

    wrapped = build_tools_for_agent(agent_name="LogAgent", tools=tools, context=None)

    assert [tool.name for tool in wrapped] == ["query_loki_logs"]
    assert wrapped[0].description == "logs"


def test_build_tools_for_agent_blocks_mutating_kubernetes_tools_in_analysis():
    tools = [
        _FakeTool(name)
        for name in sorted(KUBERNETES_ANALYSIS_TOOL_NAMES | KUBERNETES_REMEDIATION_TOOL_NAMES)
    ]

    wrapped = build_tools_for_agent(
        agent_name="KubernetesAgent",
        tools=tools,
        context=_context(remediate=False),
    )

    names = {tool.name for tool in wrapped}
    assert "resources_delete" not in names
    assert "pods_delete" not in names
    assert "pods_list" in names


def test_validate_tool_call_rejects_mutating_kubernetes_tool_during_analysis():
    registry = build_tool_registry([_FakeTool("resources_delete")])
    result = validate_tool_call(
        ToolCallContext(
            agent_name="KubernetesAgent",
            phase="analysis",
            kubernetes_policy=build_kubernetes_execution_policy(_context(remediate=False)),
        ),
        ToolInvocation(
            "resources_delete", {"namespace": "app", "kind": "Deployment", "name": "api"}
        ),
        registry["resources_delete"],
    )

    assert result.allowed is False
    assert "blocked during analysis" in result.reason


def test_validate_tool_call_injects_allowed_namespace_for_kubernetes_reads():
    registry = build_tool_registry([_FakeTool("pods_list")])
    result = validate_tool_call(
        ToolCallContext(
            agent_name="KubernetesAgent",
            phase="analysis",
            kubernetes_policy=build_kubernetes_execution_policy(_context(remediate=False)),
        ),
        ToolInvocation("pods_list", {}),
        registry["pods_list"],
    )

    assert result.allowed is True
    assert result.normalized_args["namespace"] == "app"


def test_validate_tool_call_allows_explicit_namespace_for_analysis_without_context():
    registry = build_tool_registry([_FakeTool("pods_list")])
    result = validate_tool_call(
        ToolCallContext(
            agent_name="KubernetesAgent",
            phase="analysis",
        ),
        ToolInvocation("pods_list", {"namespace": "online-boutique"}),
        registry["pods_list"],
    )

    assert result.allowed is True
    assert result.normalized_args["namespace"] == "online-boutique"


def test_validate_tool_call_requires_namespace_scope_for_remediation():
    registry = build_tool_registry([_FakeTool("resources_delete")])
    result = validate_tool_call(
        ToolCallContext(
            agent_name="KubernetesAgent",
            phase="remediation",
        ),
        ToolInvocation(
            "resources_delete",
            {"namespace": "online-boutique", "kind": "Deployment", "name": "api"},
        ),
        registry["resources_delete"],
    )

    assert result.allowed is False
    assert "requires an allowed namespace" in result.reason


def test_runtime_returns_execution_metadata_for_live_call():
    runtime = MCPToolRuntime([_FakeTool("pods_list", description="pods")])

    result = asyncio.run(
        runtime.execute(
            ToolCallContext(agent_name="KubernetesAgent", phase="analysis"),
            ToolInvocation("pods_list", {"namespace": "app"}),
        )
    )

    assert result.raw["tool"] == "pods_list"
    assert result.shaped["kind"] == "kubernetes_structured"
    assert result.shaped["content"] == result.raw
    assert result.shaped["warnings"] == []
    assert result.metadata["source"] == "live"
    assert result.metadata["agent_name"] == "KubernetesAgent"
    assert result.metadata["phase"] == "analysis"
    assert result.metadata["tool_name"] == "pods_list"
    assert result.metadata["tool_family"] == "kubernetes"
    assert result.metadata["normalized_args"]["namespace"] == "app"


def test_runtime_enforces_per_turn_tool_call_budget():
    runtime = MCPToolRuntime([_FakeTool("pods_list", description="pods")])

    async def _run():
        with tool_turn_budget(1):
            await runtime.execute(
                ToolCallContext(agent_name="KubernetesAgent", phase="analysis"),
                ToolInvocation("pods_list", {"namespace": "app"}),
            )
            await runtime.execute(
                ToolCallContext(agent_name="KubernetesAgent", phase="analysis"),
                ToolInvocation("pods_list", {"namespace": "app"}),
            )

    try:
        asyncio.run(_run())
    except RuntimeError as exc:
        assert "tool-call per specialist turn budget exceeded" in str(exc)
    else:
        raise AssertionError("Expected tool-call budget error")


def test_guarded_tool_end_to_end_routes_through_runtime_and_injects_namespace():
    runtime = MCPToolRuntime([_FakeTool("pods_list")])
    tools = build_tools_for_agent(
        agent_name="KubernetesAgent",
        tools=[_FakeTool("pods_list")],
        context=_context(remediate=False),
        runtime=runtime,
    )

    result = asyncio.run(tools[0]._arun())

    assert result["kind"] == "kubernetes_structured"
    assert result["content"]["tool"] == "pods_list"
    assert result["content"]["payload"]["namespace"] == "app"


def test_guarded_tool_raises_policy_error_for_mutating_analysis_call():
    runtime = MCPToolRuntime([_FakeTool("resources_delete")])
    tools = build_tools_for_agent(
        agent_name="KubernetesAgent",
        tools=[_FakeTool("resources_delete"), _FakeTool("pods_list")],
        context=_context(remediate=True, namespace="app"),
        runtime=runtime,
    )

    delete_tool = next(tool for tool in tools if tool.name == "resources_delete")

    try:
        asyncio.run(
            runtime.execute(
                ToolCallContext(agent_name="KubernetesAgent", phase="analysis"),
                ToolInvocation(
                    delete_tool.name,
                    {"namespace": "app", "kind": "Deployment", "name": "api"},
                ),
            )
        )
    except MCPToolPolicyError as exc:
        assert "blocked during analysis" in str(exc)
    else:
        raise AssertionError("Expected MCPToolPolicyError")


def test_minimal_result_shaper_parses_loki_json_text():
    shaped = MinimalResultShaper().shape(
        ToolCallContext(agent_name="LogAgent", phase="analysis"),
        "query_loki_logs",
        {
            "content": [
                {
                    "type": "text",
                    "text": '[{"timestamp":"1","line":"error","labels":{"service_name":"api"}}]',
                }
            ],
            "isError": False,
            "structuredContent": None,
        },
    )

    assert shaped["kind"] == "loki_structured"
    assert shaped["content"][0]["line"] == "error"
    assert shaped["warnings"] == ["parsed from json text"]


def test_minimal_result_shaper_parses_kubernetes_yaml_text_for_known_tools():
    shaped = MinimalResultShaper().shape(
        ToolCallContext(agent_name="KubernetesAgent", phase="analysis"),
        "pods_get",
        {
            "content": [
                {
                    "type": "text",
                    "text": "apiVersion: v1\nkind: Pod\nmetadata:\n  name: api\n  namespace: default\n",
                }
            ],
            "isError": False,
            "structuredContent": None,
        },
    )

    assert shaped["kind"] == "kubernetes_structured"
    assert shaped["content"]["kind"] == "Pod"
    assert shaped["content"]["metadata"]["name"] == "api"
    assert shaped["warnings"] == ["parsed from yaml text"]


def test_minimal_result_shaper_leaves_unknown_text_opaque():
    shaped = MinimalResultShaper().shape(
        ToolCallContext(agent_name="KubernetesAgent", phase="analysis"),
        "pods_list_in_namespace",
        {
            "content": [
                {
                    "type": "text",
                    "text": "NAME   READY\napi    1/1\n",
                }
            ],
            "isError": False,
            "structuredContent": None,
        },
    )

    assert shaped["kind"] == "kubernetes_text"
    assert shaped["content"] == "NAME   READY\napi    1/1\n"
    assert shaped["warnings"] == ["opaque text"]


def test_minimal_result_shaper_marks_tool_errors():
    shaped = MinimalResultShaper().shape(
        ToolCallContext(agent_name="MetricsAgent", phase="analysis"),
        "query_prometheus",
        {
            "content": [{"type": "text", "text": "bad query"}],
            "isError": True,
            "structuredContent": None,
        },
    )

    assert shaped["kind"] == "prometheus_text"
    assert shaped["content"] == "bad query"
    assert shaped["warnings"] == ["opaque text", "tool returned isError=true"]
