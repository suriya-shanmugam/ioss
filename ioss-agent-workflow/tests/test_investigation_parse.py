"""Planner JSON parsing."""

from __future__ import annotations

import json

import pytest

from investigation.parse import parse_planner_turn


def test_parse_minimal_first_turn():
    raw = json.dumps(
        {
            "insight_for_last_step": None,
            "investigation_plan": [{"tool": "get_pod_status", "args": {"namespace": "app"}, "note": "check"}],
            "next_invocation": {"tool": "get_pod_status", "args": {"namespace": "app", "label_selector": ""}},
            "diagnosis_complete": False,
        }
    )
    p = parse_planner_turn(raw)
    assert p.insight_for_last_step is None
    assert len(p.investigation_plan) == 1
    assert p.investigation_plan[0].tool == "get_pod_status"
    assert p.next_invocation == {"tool": "get_pod_status", "args": {"namespace": "app", "label_selector": ""}}
    assert p.diagnosis_complete is False


def test_parse_complete_clears_next_in_consumer_logic():
    raw = json.dumps(
        {
            "insight_for_last_step": None,
            "investigation_plan": [],
            "next_invocation": None,
            "diagnosis_complete": True,
        }
    )
    p = parse_planner_turn(raw)
    assert p.diagnosis_complete is True
    assert p.next_invocation is None


def test_parse_invalid_json_raises():
    with pytest.raises(ValueError, match="Invalid JSON"):
        parse_planner_turn("not json")


def test_parse_insight_string():
    raw = json.dumps(
        {
            "insight_for_last_step": "Errors spiked.",
            "investigation_plan": [],
            "next_invocation": None,
            "diagnosis_complete": True,
        }
    )
    p = parse_planner_turn(raw)
    assert p.insight_for_last_step == "Errors spiked."
