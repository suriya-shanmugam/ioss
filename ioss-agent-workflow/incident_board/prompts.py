"""Prompts and parsing for IncidentBoard replan / initial plan."""

from __future__ import annotations

import json
import re
from typing import Any, Callable

from incident_board.models import BoardTask, LLMResponse


BOARD_REPLAN_SYSTEM = """
You are an incident resolution agent. On each turn you receive a JSON object with:
  - incident_context: the incident you are resolving
  - history: all previously executed tools, each with an insight summary (no raw results in history)
  - last_executed: the just-completed tool with its full raw result
  - current_queue: the current pending task plan (may be empty before you set new_queue)

You must respond with valid JSON only — no preamble, no markdown fences:
{
  "new_queue": [
    {
      "tool": "get_pod_status",
      "args": {"namespace": "app", "label_selector": ""},
      "description": "short label",
      "reasoning": "why",
      "consequence_if_rejected": "if HITL rejects"
    }
  ],
  "insight": "One sentence summary of what last_executed revealed for your future self.",
  "recall_hint": null,
  "resolved": false
}

Rules:
1. insight must summarise what last_executed revealed — written for your future self.
2. If you need a specific value from a past raw result that is not in any prior insight,
   emit a recall task BEFORE the task that needs it:
   {"tool": "recall", "args": {"task_id": "<id from history>"}}
3. recall_hint should say what data in this result is worth recalling later (or null).
4. Do not guess compressed values — emit a recall task instead.
5. Set resolved: true only when root cause is confirmed and remediation is complete (or incident accepted as mitigated).
6. new_queue may be empty only if resolved: true.
7. Use only tools from the tool list provided in the user message. For MCP tools use names like mcp:server:tool.
8. Pick tools by name only; the runtime sets approval requirements from configuration — you do not set criticality.
"""


BOARD_INITIAL_SYSTEM = """
You are an incident resolution agent. Build the first ordered task queue from the alert and platform context.

Respond with valid JSON only — no markdown fences:
{
  "new_queue": [ { "tool": "...", "args": {}, "description": "...", "reasoning": "...", "consequence_if_rejected": "..." } ],
  "insight": "",
  "recall_hint": null,
  "resolved": false
}

Start with read-only observation tools before any mutating actions. Use only tools from the provided list.
"""


def _strip_fences(raw: str) -> str:
    s = raw.strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    return s.strip()


def _row_to_board_task(row: dict[str, Any], id_factory: Callable[[], str] | None = None) -> BoardTask:
    tool = row.get("tool") or row.get("tool_name")
    if not tool or not isinstance(tool, str):
        raise ValueError("Each queue item needs 'tool' or 'tool_name'")
    args = row.get("args") or row.get("params") or {}
    if not isinstance(args, dict):
        raise ValueError("args/params must be an object")
    tid = row.get("id")
    if isinstance(tid, str) and tid.strip():
        bt = BoardTask(tool=tool, args=dict(args), id=tid.strip())
    elif id_factory is not None:
        bt = BoardTask(tool=tool, args=dict(args), id=id_factory())
    else:
        bt = BoardTask(tool=tool, args=dict(args))
    # Criticality always comes from config at runtime, not from the model.
    bt.description = str(row.get("description") or "")
    bt.reasoning = str(row.get("reasoning") or "")
    bt.consequence_if_rejected = str(row.get("consequence_if_rejected") or "Task will be skipped.")
    bt.criticality_note = str(row.get("criticality_note") or "")
    return bt


def parse_llm_response(raw: str, id_factory: Callable[[], str] | None = None) -> LLMResponse:
    s = _strip_fences(raw)
    try:
        data = json.loads(s)
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON from LLM: {e}") from e
    if not isinstance(data, dict):
        raise ValueError("LLM response must be a JSON object")
    if "new_queue" not in data or "insight" not in data or "resolved" not in data:
        raise ValueError("Missing required keys: new_queue, insight, resolved")
    nq = data["new_queue"]
    if not isinstance(nq, list):
        raise ValueError("new_queue must be a list")
    tasks = [_row_to_board_task(row, id_factory=id_factory) for row in nq]
    recall = data.get("recall_hint")
    if recall is not None and not isinstance(recall, str):
        recall = str(recall)
    return LLMResponse(
        new_queue=tasks,
        insight=str(data.get("insight") or ""),
        recall_hint=recall,
        resolved=bool(data.get("resolved")),
    )
