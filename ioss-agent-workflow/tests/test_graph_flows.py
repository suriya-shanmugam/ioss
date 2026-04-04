"""
End-to-end graph scenarios with mocked Gemini (make_llm), optional HITL, and dispatch_tool.

CASE 1 — Happy path: tasks run to completion.
CASE 2 — Human rejects a MEDIUM task; analyzer replans; follow-up completes.
CASE 3 — First tool call returns error; analyzer adds recovery task; success.
CASE 4 — Work completes but final report marks incident unresolved.
"""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from graph_builder import build_graph
from hitl import ApprovalDecision, ApprovalResponse

from tests.mocks import FakeLLM, analyzer_response, task_planner_dict


def _plan_json(tasks: list[dict]) -> str:
    return json.dumps(tasks)


def _full_task(
    tid: str,
    description: str,
    tool_name: str,
    params: dict,
    criticality: str,
    status: str,
    *,
    criticality_note: str = "",
    reasoning: str = "test",
    consequence_if_rejected: str = "skip",
    depends_on: list | None = None,
) -> dict:
    return {
        "id": tid,
        "description": description,
        "tool_name": tool_name,
        "params": params,
        "criticality": criticality,
        "criticality_note": criticality_note,
        "reasoning": reasoning,
        "consequence_if_rejected": consequence_if_rejected,
        "depends_on": depends_on or [],
        "status": status,
    }


# --- CASE 1: happy path (2 SAFE tasks, all succeed) ---


def test_case_1_happy_path_all_tasks_succeed(base_initial_state: dict, sample_alert: dict):
    t1 = task_planner_dict(
        "t1",
        "List pods",
        "get_pod_status",
        {"namespace": "app", "label_selector": ""},
    )
    t2 = task_planner_dict(
        "t2",
        "Query error rate",
        "query_metrics",
        {"query": "rate(http_errors[5m])", "time_range": "30m"},
    )
    plan = _plan_json([t1, t2])

    # After t1: both tasks in list; t1 will be merged as done
    after_t1 = analyzer_response(
        [
            _full_task(
                "t1",
                "List pods",
                "get_pod_status",
                {"namespace": "app", "label_selector": ""},
                "SAFE",
                "done",
            ),
            _full_task(
                "t2",
                "Query error rate",
                "query_metrics",
                {"query": "rate(http_errors[5m])", "time_range": "30m"},
                "SAFE",
                "pending",
            ),
        ]
    )
    # After t2: all done
    after_t2 = analyzer_response(
        [
            _full_task(
                "t1",
                "List pods",
                "get_pod_status",
                {"namespace": "app", "label_selector": ""},
                "SAFE",
                "done",
            ),
            _full_task(
                "t2",
                "Query error rate",
                "query_metrics",
                {"query": "rate(http_errors[5m])", "time_range": "30m"},
                "SAFE",
                "done",
            ),
        ]
    )
    report = "INCIDENT RESOLVED: pods healthy, metrics within SLO."

    fake_llm = FakeLLM([plan, after_t1, after_t2, report])

    with patch("graph_nodes.make_llm", return_value=fake_llm):
        g = build_graph()
        out = g.invoke(base_initial_state)

    assert out["final_report"] == report
    assert all(t["status"] == "done" for t in out["tasks"])
    assert "t1" in out["results"] and "t2" in out["results"]
    assert fake_llm.invoke_count == 4


# --- CASE 2: reject MEDIUM task, replan with SAFE follow-up, complete ---


def test_case_2_reject_hitl_replan_and_complete(base_initial_state: dict):
    t1 = task_planner_dict(
        "t1",
        "Observe pods",
        "get_pod_status",
        {"namespace": "app", "label_selector": ""},
    )
    t2 = task_planner_dict(
        "t2",
        "Restart api",
        "restart_deployment",
        {"namespace": "app", "deployment_name": "api"},
        criticality="MEDIUM",
        criticality_note="rolling restart",
    )
    plan = _plan_json([t1, t2])

    after_t1 = analyzer_response(
        [
            _full_task(
                "t1",
                "Observe pods",
                "get_pod_status",
                {"namespace": "app", "label_selector": ""},
                "SAFE",
                "done",
            ),
            _full_task(
                "t2",
                "Restart api",
                "restart_deployment",
                {"namespace": "app", "deployment_name": "api"},
                "MEDIUM",
                "pending",
            ),
        ]
    )

    # t2 rejected: no tool result for t2; analyzer adds t3 verification
    after_reject = analyzer_response(
        [
            _full_task(
                "t1",
                "Observe pods",
                "get_pod_status",
                {"namespace": "app", "label_selector": ""},
                "SAFE",
                "done",
            ),
            _full_task(
                "t2",
                "Restart api",
                "restart_deployment",
                {"namespace": "app", "deployment_name": "api"},
                "MEDIUM",
                "rejected",
            ),
            _full_task(
                "t3",
                "Verify deployment state after rejected restart",
                "get_deployment_info",
                {"namespace": "app", "deployment_name": "api"},
                "SAFE",
                "pending",
            ),
        ],
        replanning_notes="Restart rejected; verifying deployment read-only.",
    )

    after_t3 = analyzer_response(
        [
            _full_task(
                "t1",
                "Observe pods",
                "get_pod_status",
                {"namespace": "app", "label_selector": ""},
                "SAFE",
                "done",
            ),
            _full_task(
                "t2",
                "Restart api",
                "restart_deployment",
                {"namespace": "app", "deployment_name": "api"},
                "MEDIUM",
                "rejected",
            ),
            _full_task(
                "t3",
                "Verify deployment state after rejected restart",
                "get_deployment_info",
                {"namespace": "app", "deployment_name": "api"},
                "SAFE",
                "done",
            ),
        ]
    )

    report = "Restart was rejected by operator; deployment verified via read-only check."

    fake_llm = FakeLLM([plan, after_t1, after_reject, after_t3, report])

    def approval(req):
        if req.task_id == "t2":
            return ApprovalResponse(
                decision=ApprovalDecision.REJECT,
                rejection_reason="Change window closed",
            )
        return ApprovalResponse(decision=ApprovalDecision.APPROVE)

    with patch("graph_nodes.make_llm", return_value=fake_llm), patch(
        "graph_nodes.request_approval", side_effect=approval
    ):
        g = build_graph()
        out = g.invoke(base_initial_state)

    assert out["final_report"] == report
    assert any(t["id"] == "t2" and t["status"] == "rejected" for t in out["tasks"])
    assert any(t["id"] == "t3" and t["status"] == "done" for t in out["tasks"])
    assert "t2" in out["results"] and out["results"]["t2"].get("skipped") is True


# --- CASE 3: tool error then analyzer recovery task succeeds ---


def test_case_3_tool_error_then_replan_succeeds(base_initial_state: dict):
    t1 = task_planner_dict(
        "t1",
        "Bad query",
        "query_metrics",
        {"query": "invalid()", "time_range": "30m"},
    )
    plan = _plan_json([t1])

    after_fail = analyzer_response(
        [
            _full_task(
                "t1",
                "Bad query",
                "query_metrics",
                {"query": "invalid()", "time_range": "30m"},
                "SAFE",
                "done",
            ),
            _full_task(
                "t2",
                "Retry with valid query",
                "query_metrics",
                {"query": "up", "time_range": "30m"},
                "SAFE",
                "pending",
            ),
        ],
        replanning_notes="First query failed; retry with valid PromQL.",
    )

    after_ok = analyzer_response(
        [
            _full_task(
                "t1",
                "Bad query",
                "query_metrics",
                {"query": "invalid()", "time_range": "30m"},
                "SAFE",
                "done",
            ),
            _full_task(
                "t2",
                "Retry with valid query",
                "query_metrics",
                {"query": "up", "time_range": "30m"},
                "SAFE",
                "done",
            ),
        ]
    )

    report = "Metrics recovered after retry with valid query."

    fake_llm = FakeLLM([plan, after_fail, after_ok, report])

    calls: list[tuple[str, dict]] = []

    def dispatch(name: str, params: dict):
        calls.append((name, dict(params)))
        if name == "query_metrics" and params.get("query") == "invalid()":
            return {"error": "bad query", "detail": "parse error"}
        return {"query": params.get("query"), "ok": True, "results": []}

    with patch("graph_nodes.make_llm", return_value=fake_llm), patch(
        "graph_nodes.dispatch_tool", side_effect=dispatch
    ):
        g = build_graph()
        out = g.invoke(base_initial_state)

    assert out["final_report"] == report
    assert out["results"]["t1"].get("error") == "bad query"
    assert out["results"]["t2"].get("ok") is True
    assert any(c[0] == "query_metrics" and c[1].get("query") == "invalid()" for c in calls)
    assert any(c[0] == "query_metrics" and c[1].get("query") == "up" for c in calls)


# --- CASE 4: flow completes but report marks incident unresolved ---


def test_case_4_completed_with_unresolved_summary(base_initial_state: dict):
    t1 = task_planner_dict(
        "t1",
        "Check pods",
        "get_pod_status",
        {"namespace": "app", "label_selector": ""},
    )
    plan = _plan_json([t1])

    after_t1 = analyzer_response(
        [
            _full_task(
                "t1",
                "Check pods",
                "get_pod_status",
                {"namespace": "app", "label_selector": ""},
                "SAFE",
                "done",
            ),
        ]
    )

    report = """
## Incident status: UNRESOLVED

Observations were gathered but root cause remains unknown.
No safe remediation was applied within the window.

**Recommendations:** escalate to on-call; review node logs manually.
"""

    fake_llm = FakeLLM([plan, after_t1, report.strip()])

    with patch("graph_nodes.make_llm", return_value=fake_llm):
        g = build_graph()
        out = g.invoke(base_initial_state)

    assert "UNRESOLVED" in out["final_report"]
    assert out["tasks"][0]["status"] == "done"
    assert "t1" in out["results"]
