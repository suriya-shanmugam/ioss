"""Final incident report prompt."""

from __future__ import annotations

import json

from prompts import REPORT_PROMPT


def report_prompt_prefix(state: dict) -> str:
    parts: list[str] = []
    if state.get("session_stuck_reason"):
        parts.append(f"Note: {state['session_stuck_reason']}")
    if int(state.get("remediation_step_count") or 0) >= int(state.get("remediation_max_steps") or 0):
        parts.append(f"Note: remediation_max_steps ({state.get('remediation_max_steps')}) reached.")
    if not parts:
        return ""
    return "\n\n".join(parts) + "\n\n"


def ledger_results_for_report(ledger_dict: dict) -> str:
    entries = (ledger_dict or {}).get("entries") or []
    return json.dumps(entries, indent=2, default=str)[:8000]


def remediation_plan_text(plan: list) -> str:
    if not plan:
        return "(empty remediation plan)"
    return json.dumps(plan, indent=2, default=str)


def build_final_report_prompt(state: dict) -> str:
    prefix = report_prompt_prefix(state)
    body = REPORT_PROMPT.format(
        alert=json.dumps(state["alert"], indent=2),
        diagnosis_context=json.dumps(state["diagnosis_context"], indent=2),
        tasks_summary=remediation_plan_text(state.get("remediation_plan") or [])
        + "\n\nExecution ledger (chronological):\n"
        + ledger_results_for_report(state.get("execution_ledger") or {}),
        results=ledger_results_for_report(state.get("execution_ledger") or {}),
    )
    return prefix + body
