"""Unit tests for IncidentBoard, prompts parsing, and board graph wiring."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from graph_builder_board import build_board_graph
from hitl import ApprovalDecision, ApprovalResponse
from incident_board import IncidentBoard, parse_llm_response
from incident_board.models import IncidentContext
from incident_board.prompts import BOARD_REPLAN_SYSTEM
from models import BoardAgentState


@pytest.fixture
def sample_ctx() -> IncidentContext:
    return IncidentContext(
        incident_id="i1",
        title="Test",
        description="desc",
        severity="high",
        metadata={},
    )


def test_enqueue_replaces_pending_and_keeps_history(sample_ctx: IncidentContext):
    b = IncidentBoard(sample_ctx)
    from incident_board.models import BoardTask

    a = BoardTask(id="a", tool="t1", args={})
    b.enqueue([a])
    t = b.start_next()
    assert t is not None
    b.complete(t, {"ok": 1})
    b.update_insight("a", "learned", "hint")
    b.enqueue([BoardTask(id="b", tool="t2", args={})])
    assert "a" in b._index
    assert b.history[0].id == "a"
    assert b.queue == ["b"]


def test_build_llm_input_omits_result_from_history(sample_ctx: IncidentContext):
    from incident_board.models import BoardTask

    b = IncidentBoard(sample_ctx)
    b.enqueue([BoardTask(id="x", tool="probe", args={"k": 1})])
    t = b.start_next()
    assert t is not None
    b.complete(t, {"secret": 99})
    payload = b.build_llm_input(t)
    assert payload["last_executed"]["result"] == {"secret": 99}
    hist = payload["history"][0]
    assert "result" not in hist


def test_recall_and_resolve_ref(sample_ctx: IncidentContext):
    from incident_board.models import BoardTask

    b = IncidentBoard(sample_ctx)
    b.enqueue([BoardTask(id="p1", tool="x", args={})])
    t = b.start_next()
    assert t is not None
    b.complete(t, {"uid": "abc"})
    out = b.resolve_ref({"ref": "$ref:p1"})
    assert out == {"ref": {"uid": "abc"}}
    assert b.recall("p1") == {"uid": "abc"}


def test_parse_llm_response_id_factory():
    raw = json.dumps(
        {
            "new_queue": [{"tool": "get_pod_status", "args": {"namespace": "app"}}],
            "insight": "ok",
            "resolved": False,
        }
    )
    r = parse_llm_response(raw, id_factory=lambda: "fixedid")
    assert len(r.new_queue) == 1
    assert r.new_queue[0].id == "fixedid"


def test_from_dict_roundtrip(sample_ctx: IncidentContext):
    from incident_board.models import BoardTask

    b = IncidentBoard(sample_ctx)
    b.enqueue([BoardTask(id="z", tool="z", args={})])
    t = b.start_next()
    assert t is not None
    b.complete(t, {"r": 1})
    d = b.to_dict()
    b2 = IncidentBoard.from_dict(d)
    assert len(b2.history) == 1
    assert b2.history[0] is b2._index["z"]


def test_board_graph_one_step_mocked(sample_alert: dict, base_board_state: BoardAgentState):
    """Single SAFE tool: seed -> execute -> replan (resolved)."""
    seed_json = json.dumps(
        {
            "new_queue": [
                {
                    "tool": "get_pod_status",
                    "args": {"namespace": "app", "label_selector": ""},
                    "criticality": "SAFE",
                    "description": "pods",
                    "reasoning": "look",
                    "consequence_if_rejected": "skip",
                }
            ],
            "insight": "",
            "resolved": False,
        }
    )
    replan_json = json.dumps(
        {
            "new_queue": [],
            "insight": "Pods healthy.",
            "resolved": True,
        }
    )
    report_text = "## Incident report\nAll good."

    class SeqLLM:
        def __init__(self, responses: list[str]):
            self._responses = list(responses)
            self.i = 0

        def invoke(self, _prompt):  # noqa: ANN001
            from types import SimpleNamespace

            s = self._responses[self.i]
            self.i += 1
            return SimpleNamespace(content=s)

    llm = SeqLLM([seed_json, replan_json, report_text])

    auto = ApprovalResponse(decision=ApprovalDecision.APPROVE)

    with (
        patch("graph_board_nodes.make_llm", return_value=llm),
        patch("graph_board_nodes.request_approval", return_value=auto),
    ):
        g = build_board_graph()
        out = g.invoke(base_board_state)

    assert out["board_resolved"] is True
    hist = out["board"]["history"]
    assert len(hist) == 1
    assert hist[0]["insight"] == "Pods healthy."


@pytest.fixture
def base_board_state(sample_alert: dict) -> BoardAgentState:
    return {
        "alert": sample_alert,
        "config_context": "",
        "runbook_context": "",
        "platform_context": "",
        "tool_registry": {},
        "board": {},
        "board_last_completed_id": "",
        "board_resolved": False,
        "board_step_count": 0,
        "board_max_steps": 40,
        "board_stuck_reason": "",
        "final_report": "",
    }


def test_prompts_export_board_replan_system():
    assert "insight" in BOARD_REPLAN_SYSTEM
