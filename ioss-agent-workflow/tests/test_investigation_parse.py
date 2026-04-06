"""Planner JSON parsing."""

from __future__ import annotations

import json

import pytest

from investigation.parse import parse_planner_turn


def test_parse_minimal_first_turn():
    raw = json.dumps(
        {
            "insight_for_last_step": None,
            "remediation_plan": [
                {
                    "tool": "restart_deployment",
                    "args": {"namespace": "app", "deployment_name": "api"},
                    "note": "restart deployment",
                }
            ],
            "next_action": {
                "tool": "restart_deployment",
                "args": {"namespace": "app", "deployment_name": "api"},
            },
            "execution_complete": False,
        }
    )
    p = parse_planner_turn(raw)
    assert p.insight_for_last_step is None
    assert len(p.remediation_plan) == 1
    assert p.remediation_plan[0].tool == "restart_deployment"
    assert p.next_action == {
        "tool": "restart_deployment",
        "args": {"namespace": "app", "deployment_name": "api"},
    }
    assert p.execution_complete is False


def test_parse_complete_clears_next_in_consumer_logic():
    raw = json.dumps(
        {
            "insight_for_last_step": None,
            "remediation_plan": [],
            "next_action": None,
            "execution_complete": True,
        }
    )
    p = parse_planner_turn(raw)
    assert p.execution_complete is True
    assert p.next_action is None


def test_parse_invalid_json_raises():
    with pytest.raises(ValueError, match="Invalid JSON"):
        parse_planner_turn("not json")


def test_parse_insight_string():
    raw = json.dumps(
        {
            "insight_for_last_step": "Errors spiked.",
            "remediation_plan": [],
            "next_action": None,
            "execution_complete": True,
        }
    )
    p = parse_planner_turn(raw)
    assert p.insight_for_last_step == "Errors spiked."
