"""User JSON payload for planner LLM calls."""

from __future__ import annotations

import json
from typing import Any


def tool_registry_lines(registry: dict) -> str:
    return "\n".join(
        f"- {name}: {meta.description}"
        for name, meta in sorted(registry.items(), key=lambda kv: kv[0])
    )


def build_planner_user_message(state: dict, ledger_summary: list[dict[str, Any]]) -> str:
    payload = {
        "tool_list": tool_registry_lines(state["tool_registry"]),
        "incident_context": {
            "alert": state["alert"],
            "diagnosis_context": state["diagnosis_context"],
            "platform_context": state["platform_context"],
        },
        "remediation_plan": state.get("remediation_plan") or [],
        "execution_ledger_summary": ledger_summary,
        "last_execution": state.get("last_execution"),
    }
    return json.dumps(payload, indent=2, default=str)
