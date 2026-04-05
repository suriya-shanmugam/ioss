"""Assign criticality from the tool registry only (not from the LLM)."""

from __future__ import annotations

from tools import get_effective_criticality


def criticality_for_board_task(tool_name: str, registry: dict) -> str:
    if tool_name == "recall":
        return "SAFE"
    return get_effective_criticality(tool_name, {}, registry)


def apply_criticality_to_tasks(tasks: list, registry: dict) -> None:
    for t in tasks:
        t.criticality = criticality_for_board_task(t.tool, registry)
