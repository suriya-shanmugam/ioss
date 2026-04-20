from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

WORKFLOW_ROOT = Path(__file__).resolve().parents[2] / "ioss-agent-workflow"


def _clear_workflow_modules() -> None:
    for name in (
        "context_loader",
        "execution_policy",
        "graph_builder",
        "graph_investigation",
        "graph_investigation.executor",
        "graph_investigation.nodes",
        "graph_investigation.prompt_build",
        "graph_investigation.reporting",
        "investigation",
        "investigation.ledger",
        "investigation.models",
        "investigation.parse",
        "investigation.prompts",
        "llm_factory",
        "mcp_bridge",
        "prompts",
        "runbook_resolver",
        "runner",
        "state",
        "tool_guardrails",
        "tools",
    ):
        sys.modules.pop(name, None)


@pytest.fixture
def workflow_modules(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    monkeypatch.syspath_prepend(str(WORKFLOW_ROOT))
    _clear_workflow_modules()
    return SimpleNamespace(
        graph_builder=importlib.import_module("graph_builder"),
        runner=importlib.import_module("runner"),
        state=importlib.import_module("state"),
    )


@pytest.fixture(autouse=True)
def no_mcp_discovery(
    monkeypatch: pytest.MonkeyPatch,
    workflow_modules: SimpleNamespace,
) -> None:
    registry = {
        "mcp:kubernetes:pods_delete": workflow_modules.state.ToolMeta(
            name="mcp:kubernetes:pods_delete",
            description="Delete a pod",
            criticality="MEDIUM",
            params=["namespace", "name"],
        ),
        "mcp:kubernetes:resources_scale": workflow_modules.state.ToolMeta(
            name="mcp:kubernetes:resources_scale",
            description="Scale a workload",
            criticality="HIGH",
            params=["apiVersion", "kind", "name", "namespace", "replicas"],
        ),
    }

    def _builtin_only(_root=None) -> dict:
        return dict(registry)

    monkeypatch.setattr("tools.build_effective_tool_registry", _builtin_only)
    monkeypatch.setattr("context_loader.build_effective_tool_registry", _builtin_only)


@pytest.fixture
def sample_alert() -> dict:
    return {
        "alertname": "TestAlert",
        "severity": "warning",
        "namespace": "app",
        "service": "api",
        "summary": "test",
        "description": "test incident",
        "labels": {},
        "fired_at": "2026-04-03T12:00:00Z",
    }


@pytest.fixture
def base_agent_state(sample_alert: dict) -> dict:
    return {
        "alert": sample_alert,
        "diagnosis_context": {
            "incident_summary": "api deployment is degraded",
            "scope": {
                "namespace": "app",
                "service": "api",
                "workload_kind": "Deployment",
                "workload_name": "api",
            },
            "hypothesis": {
                "category": "crash_loop",
                "statement": "api pods are crash looping",
                "confidence": "high",
            },
            "evidence": [{"source": "kubernetes", "summary": "replicas unavailable"}],
            "candidate_targets": {
                "deployment_name": "api",
                "pod_names": ["api-123"],
                "node_names": [],
            },
        },
        "execution_policy": {
            "namespace": "app",
            "workload_kind": "Deployment",
            "workload_name": "api",
            "deployment_name": "api",
            "pod_names": ["api-123"],
            "node_names": [],
        },
        "config_context": "",
        "runbook_context": "",
        "platform_context": "",
        "tool_registry": {},
        "remediation_plan": [],
        "execution_ledger": {},
        "next_action": None,
        "execution_complete": False,
        "last_execution": None,
        "remediation_step_count": 0,
        "remediation_max_steps": 40,
        "session_stuck_reason": "",
        "final_report": "",
    }


def _planner_opening() -> str:
    return json.dumps(
        {
            "insight_for_last_step": None,
            "remediation_plan": [
                {
                    "tool": "mcp:kubernetes:pods_delete",
                    "args": {"namespace": "app", "name": "api-123"},
                    "note": "delete the crash looping pod so the deployment recreates it",
                }
            ],
            "next_action": {
                "tool": "mcp:kubernetes:pods_delete",
                "args": {"namespace": "app", "name": "api-123"},
            },
            "execution_complete": False,
        }
    )


def _planner_after_exec() -> str:
    return json.dumps(
        {
            "insight_for_last_step": "Deleted the crash looping api-123 pod so the deployment can recreate it.",
            "remediation_plan": [],
            "next_action": None,
            "execution_complete": True,
        }
    )


def test_graph_one_invocation_then_complete(
    workflow_modules: SimpleNamespace,
    base_agent_state: dict,
):
    report = "## Report\nDone."
    llm_responses = [_planner_opening(), _planner_after_exec(), report]

    class SeqLLM:
        def __init__(self, responses: list[str]):
            self._q = list(responses)

        def invoke(self, _prompt, config=None):
            _ = config
            return SimpleNamespace(content=self._q.pop(0))

    with (
        patch("graph_investigation.nodes.make_llm", return_value=SeqLLM(llm_responses)),
        patch(
            "graph_investigation.executor.dispatch_tool",
            return_value={
                "mcp": True,
                "isError": False,
                "content": [{"type": "text", "text": "pod deleted"}],
            },
        ),
    ):
        graph = workflow_modules.graph_builder.build_graph()
        out = graph.invoke(base_agent_state)

    assert out["execution_complete"] is True
    assert out["final_report"] == report
    entries = (out.get("execution_ledger") or {}).get("entries") or []
    assert len(entries) == 1
    assert entries[0]["tool"] == "mcp:kubernetes:pods_delete"
    assert (
        entries[0]["insight"]
        == "Deleted the crash looping api-123 pod so the deployment can recreate it."
    )


def test_route_stops_when_no_next_invocation(
    workflow_modules: SimpleNamespace,
    base_agent_state: dict,
):
    stuck = json.dumps(
        {
            "insight_for_last_step": None,
            "remediation_plan": [],
            "next_action": None,
            "execution_complete": False,
        }
    )
    report = "Stopped."

    class SeqLLM:
        def __init__(self, responses: list[str]):
            self._q = list(responses)

        def invoke(self, _prompt, config=None):
            _ = config
            return SimpleNamespace(content=self._q.pop(0))

    with patch("graph_investigation.nodes.make_llm", return_value=SeqLLM([stuck, report])):
        graph = workflow_modules.graph_builder.build_graph()
        out = graph.invoke(base_agent_state)

    assert out.get("session_stuck_reason")
    assert (
        "next_action" in out["session_stuck_reason"].lower()
        or "No next" in out["session_stuck_reason"]
    )
    entries = (out.get("execution_ledger") or {}).get("entries") or []
    assert len(entries) == 0


def test_graph_blocks_out_of_scope_invocation(
    workflow_modules: SimpleNamespace,
    base_agent_state: dict,
):
    opening = json.dumps(
        {
            "insight_for_last_step": None,
            "remediation_plan": [
                {
                    "tool": "mcp:kubernetes:pods_delete",
                    "args": {"namespace": "other", "name": "api-999"},
                    "note": "delete an unrelated pod",
                }
            ],
            "next_action": {
                "tool": "mcp:kubernetes:pods_delete",
                "args": {"namespace": "other", "name": "api-999"},
            },
            "execution_complete": False,
        }
    )
    follow_up = json.dumps(
        {
            "insight_for_last_step": "The attempted remediation was blocked by execution policy.",
            "remediation_plan": [],
            "next_action": None,
            "execution_complete": True,
        }
    )
    report = "Blocked."

    class SeqLLM:
        def __init__(self, responses: list[str]):
            self._q = list(responses)

        def invoke(self, _prompt, config=None):
            _ = config
            return SimpleNamespace(content=self._q.pop(0))

    with patch(
        "graph_investigation.nodes.make_llm", return_value=SeqLLM([opening, follow_up, report])
    ):
        graph = workflow_modules.graph_builder.build_graph()
        out = graph.invoke(base_agent_state)

    assert "outside allowed namespace" in out["session_stuck_reason"]
    entries = (out.get("execution_ledger") or {}).get("entries") or []
    assert len(entries) == 1
    assert entries[0]["result"]["blocked_by_policy"] is True


def test_runner_does_not_count_blocked_actions(
    workflow_modules: SimpleNamespace,
    base_agent_state: dict,
):
    class FakeGraph:
        def invoke(self, _state, config=None):
            _ = config
            return {
                "final_report": "Blocked.",
                "execution_ledger": {
                    "entries": [
                        {
                            "unique_id": "u1",
                            "tool": "mcp:kubernetes:pods_delete",
                            "args": {"namespace": "other", "name": "api-999"},
                            "result": {
                                "blocked_by_policy": True,
                                "reason": "Namespace 'other' is outside allowed namespace 'app'.",
                            },
                        }
                    ]
                },
                "session_stuck_reason": "Namespace 'other' is outside allowed namespace 'app'.",
                "execution_complete": True,
            }

    with patch("runner.build_graph", return_value=FakeGraph()):
        result = workflow_modules.runner.run_remediation_workflow(
            diagnosis_context=base_agent_state["diagnosis_context"],
            alert=base_agent_state["alert"],
        )

    assert result["executed_actions"] == []
    assert result["action_count"] == 0
