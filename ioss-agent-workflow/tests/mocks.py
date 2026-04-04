"""Shared mocks for graph integration tests."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any


class FakeLLM:
    """Returns canned `content` strings from a queue (FIFO)."""

    def __init__(self, responses: list[str]) -> None:
        self._queue = list(responses)
        self.invoke_count = 0

    def invoke(self, _prompt: str) -> SimpleNamespace:
        self.invoke_count += 1
        if not self._queue:
            raise RuntimeError(f"FakeLLM: no more responses (call {self.invoke_count})")
        return SimpleNamespace(content=self._queue.pop(0))


def task_planner_dict(
    tid: str,
    description: str,
    tool_name: str,
    params: dict,
    criticality: str = "SAFE",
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
    }


def analyzer_response(tasks: list[dict], replanning_notes: str = "") -> str:
    return json.dumps({"tasks": tasks, "replanning_notes": replanning_notes})
