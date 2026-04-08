"""Parse planner JSON from the LLM."""

from __future__ import annotations

import json
import re
from typing import Any

from .models import PlannedStep, PlannerTurn


def _strip_fences(raw: str) -> str:
    s = raw.strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    return s.strip()


def _fix_invalid_escapes(s: str) -> str:
    # JSON does not allow \' — LLMs produce this when embedding shell strings
    # with single quotes (e.g. echo 'Crashing...'). Replace with the bare char.
    _VALID = set('"\\/ bfnrtu')
    out = []
    i = 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s) and s[i + 1] not in _VALID:
            out.append(s[i + 1])
            i += 2
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def _planned_step(row: dict[str, Any]) -> PlannedStep:
    if "tool" not in row or not isinstance(row["tool"], str):
        raise ValueError("Each remediation_plan item needs a string 'tool'")
    args = row.get("args") or {}
    if not isinstance(args, dict):
        raise ValueError("remediation_plan[].args must be an object")
    return PlannedStep(
        tool=row["tool"].strip(),
        args=dict(args),
        note=str(row.get("note") or ""),
    )


def _next_action_block(block: Any) -> dict[str, Any] | None:
    if block is None:
        return None
    if not isinstance(block, dict):
        raise ValueError("next_action must be an object or null")
    tool = block.get("tool")
    if not tool or not isinstance(tool, str):
        raise ValueError("next_action.tool is required")
    args = block.get("args") or {}
    if not isinstance(args, dict):
        raise ValueError("next_action.args must be an object")
    return {"tool": tool.strip(), "args": dict(args)}


def parse_planner_turn(raw: str) -> PlannerTurn:
    s = _strip_fences(raw)
    try:
        data = json.loads(s)
    except json.JSONDecodeError:
        s = _fix_invalid_escapes(s)
        try:
            data = json.loads(s)
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON from planner: {e}") from e
    if not isinstance(data, dict):
        raise ValueError("Planner response must be a JSON object")

    raw_insight = data.get("insight_for_last_step")
    if raw_insight is None:
        insight = None
    elif isinstance(raw_insight, str):
        insight = raw_insight.strip() or None
    else:
        insight = str(raw_insight).strip() or None

    plan_raw = data.get("remediation_plan")
    if not isinstance(plan_raw, list):
        raise ValueError("remediation_plan must be a list")
    plan = [_planned_step(x) for x in plan_raw]

    next_action = _next_action_block(data.get("next_action"))

    complete = bool(data.get("execution_complete"))

    return PlannerTurn(
        insight_for_last_step=insight,
        remediation_plan=plan,
        next_action=next_action,
        execution_complete=complete,
    )
