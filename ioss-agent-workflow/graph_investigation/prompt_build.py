"""User JSON payload for planner LLM calls."""

from __future__ import annotations

import json
from typing import Any


def tool_registry_lines(registry: dict) -> str:
    return "\n".join(
        f"- {name}: params={list(meta.params)}; {meta.description}"
        for name, meta in sorted(registry.items(), key=lambda kv: kv[0])
    )


def _tool_registry_payload(registry: dict) -> dict[str, dict[str, Any]]:
    return {
        name: {
            "description": meta.description,
            "params": list(meta.params),
            "param_count": len(meta.params),
            "criticality": meta.criticality,
            "criticality_note": meta.criticality_note,
        }
        for name, meta in sorted(registry.items(), key=lambda kv: kv[0])
    }


_RAW_RESULT_MAX_CHARS = 6000


def _slim_k8s_resource(raw: Any) -> Any:
    """Strip managedFields from a Kubernetes resource dict.

    managedFields alone can exceed 2000 chars and pushes the container spec
    (where `command` lives) past the truncation cutoff. Removing it keeps the
    spec and status fully visible while discarding data the planner never needs.
    status is intentionally kept — replica counts and conditions are legitimately
    useful for future runbook verification steps.
    """
    if not isinstance(raw, dict):
        return raw
    slimmed = dict(raw)
    if "metadata" in slimmed and isinstance(slimmed["metadata"], dict):
        slimmed["metadata"] = {
            k: v for k, v in slimmed["metadata"].items() if k != "managedFields"
        }
    return slimmed


def _truncate_last_execution(last_execution: dict[str, Any] | None) -> dict[str, Any] | None:
    if not last_execution:
        return last_execution
    raw = last_execution.get("raw_result")
    if raw is None:
        return last_execution
    raw_val = _slim_k8s_resource(raw) if isinstance(raw, dict) else raw
    raw_str = json.dumps(raw_val, default=str) if not isinstance(raw_val, str) else raw_val
    if len(raw_str) > _RAW_RESULT_MAX_CHARS:
        raw_str = raw_str[:_RAW_RESULT_MAX_CHARS] + "... [truncated]"
    return {**last_execution, "raw_result": raw_str}


def build_planner_user_message(state: dict, ledger_summary: list[dict[str, Any]]) -> str:
    tool_registry = state["tool_registry"]
    payload = {
        "tool_list": tool_registry_lines(tool_registry),
        "tool_registry": _tool_registry_payload(tool_registry),
        "incident_context": {
            "alert": state["alert"],
            "diagnosis_context": state["diagnosis_context"],
            "execution_policy": state.get("execution_policy") or {},
            "platform_context": state["platform_context"],
        },
        "tool_call_rules": {
            "use_only_listed_tools": True,
            "copy_tool_name_exactly": True,
            "copy_arg_keys_exactly_from_tool_registry": True,
            "do_not_invent_arg_names": True,
            "omit_unknown_args": True,
        },
        "remediation_plan": state.get("remediation_plan") or [],
        "execution_ledger_summary": ledger_summary,
        "last_execution": _truncate_last_execution(state.get("last_execution")),
    }
    return json.dumps(payload, indent=2, default=str)
