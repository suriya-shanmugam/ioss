"""Build final incident report prompt from board state."""

from __future__ import annotations

import json

from prompts import REPORT_PROMPT


def history_tasks_summary(board_dict: dict) -> str:
    history = board_dict.get("history") or []
    if not history:
        return "(no completed tasks)"
    lines = []
    for h in history:
        lines.append(
            f"[{h.get('status')}] {h.get('id')} ({h.get('criticality')}): "
            f"{h.get('description', '')} — insight: {h.get('insight', '')}"
        )
    return "\n".join(lines)


def history_results_json(board_dict: dict, max_chars: int = 8000) -> str:
    history = board_dict.get("history") or []
    results = {h["id"]: h.get("result") for h in history if h.get("id")}
    return json.dumps(results, indent=2, default=str)[:max_chars]


def report_prompt_prefix(state: dict) -> str:
    parts: list[str] = []
    if state.get("board_stuck_reason"):
        parts.append(f"Note: {state['board_stuck_reason']}")
    if int(state.get("board_step_count") or 0) >= int(state.get("board_max_steps") or 0):
        parts.append(f"Note: board_max_steps ({state.get('board_max_steps')}) reached.")
    if not parts:
        return ""
    return "\n\n".join(parts) + "\n\n"


def build_final_report_prompt(state: dict) -> str:
    board_dict = state["board"]
    prefix = report_prompt_prefix(state)
    body = REPORT_PROMPT.format(
        alert=json.dumps(state["alert"], indent=2),
        tasks_summary=history_tasks_summary(board_dict),
        results=history_results_json(board_dict),
    )
    return prefix + body
