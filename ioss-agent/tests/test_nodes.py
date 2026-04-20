import asyncio
from types import SimpleNamespace

import nodes
import pytest
from langchain_core.messages import HumanMessage


class _FakeStructuredLLM:
    async def ainvoke(self, messages):
        raise RuntimeError("boom")


class _FakeSupervisorLLM:
    def with_structured_output(self, model_cls, **kwargs):
        return _FakeStructuredLLM()


class _FakeAgent:
    def __init__(self):
        self.calls = []

    async def ainvoke(self, payload, config=None):
        self.calls.append((payload, config))
        return {"messages": []}


def _budget_config():
    return SimpleNamespace(
        diagnosis_specialist_invocation_limit=5,
        diagnosis_turn_tool_call_limit=4,
    )


def test_supervisor_node_finishes_on_structured_routing_failure(monkeypatch):
    async def _fail_invoke_structured(role, schema, payload, *, logger, config=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(nodes, "invoke_structured", _fail_invoke_structured)
    monkeypatch.setattr(nodes, "get_supervisor_prompt", lambda context: "prompt")

    result = asyncio.run(nodes.supervisor_node({"messages": [HumanMessage(content="investigate")]}))

    assert result["next"] == "FINISH"
    assert "routing failed" in result["messages"][0].content.lower()
    assert (
        result["messages"][0]
        .additional_kwargs["reasoning"]
        .startswith("Supervisor structured routing failed")
    )


def test_supervisor_decision_schema_forbids_extra_properties():
    schema = nodes.SupervisorDecision.model_json_schema()

    assert schema["additionalProperties"] is False


def test_supervisor_node_uses_worker_status_to_escalate_inconclusive_finish(monkeypatch):
    async def _return_finish(role, schema, payload, *, logger, config=None):
        return nodes.SupervisorDecision(
            next="FINISH",
            reasoning="Enough information gathered.",
            response="RESOLUTION SUMMARY: done",
        )

    monkeypatch.setattr(nodes, "invoke_structured", _return_finish)
    monkeypatch.setattr(nodes, "get_supervisor_prompt", lambda context: "prompt")

    result = asyncio.run(
        nodes.supervisor_node(
            {
                "messages": [HumanMessage(content="investigate")],
                "worker_reports": {
                    "log": {
                        "valid": True,
                        "report": {
                            "summary": "Still investigating timeouts",
                            "evidence": [],
                            "confidence": "low",
                            "status": "inconclusive",
                        },
                    }
                },
            }
        )
    )

    assert result["next"] == "FINISH"
    assert "escalate" in result["messages"][0].content.lower()


def test_create_agent_node_passes_role_recursion_limit(monkeypatch):
    agent = _FakeAgent()
    monkeypatch.setattr(
        nodes,
        "get_role_config",
        lambda role: SimpleNamespace(recursion_limit=17),
    )
    monkeypatch.setattr(nodes, "get_config", _budget_config)

    agent_node = nodes.create_agent_node(agent, "LogAgent")

    asyncio.run(agent_node({"messages": [HumanMessage(content="check logs")]}))

    assert agent.calls == [
        (
            {"messages": [HumanMessage(content="check logs")]},
            {"recursion_limit": 17},
        )
    ]


def test_context_aware_agent_node_passes_role_recursion_limit(monkeypatch):
    created_agent = _FakeAgent()
    monkeypatch.setattr(
        nodes,
        "get_role_config",
        lambda role: SimpleNamespace(recursion_limit=9),
    )
    monkeypatch.setattr(nodes, "get_config", _budget_config)

    def _agent_factory(tools, context):
        return created_agent

    agent_node = nodes.create_context_aware_agent_node(_agent_factory, "MetricsAgent", [])

    asyncio.run(agent_node({"messages": [HumanMessage(content="check metrics")]}))

    assert created_agent.calls == [
        ({"messages": [HumanMessage(content="check metrics")]}, {"recursion_limit": 9})
    ]


def test_create_agent_node_enforces_specialist_invocation_limit(monkeypatch):
    agent = _FakeAgent()
    monkeypatch.setattr(
        nodes,
        "get_role_config",
        lambda role: SimpleNamespace(recursion_limit=17),
    )
    monkeypatch.setattr(
        nodes,
        "get_config",
        lambda: SimpleNamespace(
            diagnosis_specialist_invocation_limit=1,
            diagnosis_turn_tool_call_limit=4,
        ),
    )

    agent_node = nodes.create_agent_node(agent, "LogAgent")

    with pytest.raises(RuntimeError, match="specialist invocation budget exceeded"):
        asyncio.run(
            agent_node(
                {
                    "messages": [HumanMessage(content="check logs")],
                    "specialist_invocation_count": 1,
                }
            )
        )
