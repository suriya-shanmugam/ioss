"""End-to-end remediation graph with mocked LLM and MCP execution."""

from __future__ import annotations

import json
from unittest.mock import patch

from graph_builder import build_graph
from models import AgentState


def _planner_opening():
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


def _planner_after_exec():
    return json.dumps(
        {
            "insight_for_last_step": "Deleted the crash looping api-123 pod so the deployment can recreate it.",
            "remediation_plan": [],
            "next_action": None,
            "execution_complete": True,
        }
    )


def test_graph_one_invocation_then_complete(base_agent_state: AgentState):
    report = "## Report\nDone."
    llm_responses = [_planner_opening(), _planner_after_exec(), report]

    class SeqLLM:
        def __init__(self, responses: list[str]):
            self._q = list(responses)

        def invoke(self, _prompt):
            from types import SimpleNamespace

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
        g = build_graph()
        out = g.invoke(base_agent_state)

    assert out["execution_complete"] is True
    assert out["final_report"] == report
    entries = (out.get("execution_ledger") or {}).get("entries") or []
    assert len(entries) == 1
    assert entries[0]["tool"] == "mcp:kubernetes:pods_delete"
    assert entries[0]["insight"] == "Deleted the crash looping api-123 pod so the deployment can recreate it."


def test_route_stops_when_no_next_invocation(base_agent_state: AgentState):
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

        def invoke(self, _prompt):
            from types import SimpleNamespace

            return SimpleNamespace(content=self._q.pop(0))

    with patch("graph_investigation.nodes.make_llm", return_value=SeqLLM([stuck, report])):
        g = build_graph()
        out = g.invoke(base_agent_state)

    assert out.get("session_stuck_reason")
    assert "next_action" in out["session_stuck_reason"].lower() or "No next" in out["session_stuck_reason"]
    entries = (out.get("execution_ledger") or {}).get("entries") or []
    assert len(entries) == 0
