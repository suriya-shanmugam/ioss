from __future__ import annotations

import json

from graph_investigation.prompt_build import build_planner_user_message
from models import ToolMeta


def test_build_planner_user_message_includes_structured_tool_schema():
    state = {
        "alert": {"alertname": "TestAlert"},
        "diagnosis_context": {"incident_summary": "api degraded"},
        "execution_policy": {"namespace": "app"},
        "platform_context": "platform context",
        "tool_registry": {
            "mcp:kubernetes:pods_delete": ToolMeta(
                name="mcp:kubernetes:pods_delete",
                description="Delete a pod",
                criticality="MEDIUM",
                params=["namespace", "name"],
                criticality_note="Deletes a pod",
            )
        },
        "remediation_plan": [],
        "last_execution": None,
    }

    payload = json.loads(build_planner_user_message(state, []))

    assert payload["tool_call_rules"]["copy_tool_name_exactly"] is True
    assert payload["tool_call_rules"]["copy_arg_keys_exactly_from_tool_registry"] is True
    tool_meta = payload["tool_registry"]["mcp:kubernetes:pods_delete"]
    assert tool_meta["params"] == ["namespace", "name"]
    assert tool_meta["param_count"] == 2
    assert "params=['namespace', 'name']" in payload["tool_list"]
