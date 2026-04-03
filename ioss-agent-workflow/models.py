"""
Typed models shared across the agent code.
"""

from typing import Any
from typing_extensions import TypedDict


class Task(TypedDict):
    id: str
    description: str          # short human-readable description
    tool_name: str            # exact tool name
    params: dict
    criticality: str          # resolved effective criticality
    criticality_note: str
    reasoning: str
    consequence_if_rejected: str
    depends_on: list[str]
    status: str               # pending | approved | rejected | done | skipped


class AgentState(TypedDict):
    # Inputs
    alert: dict               # raw Grafana alert payload
    config_context: str       # config/*.yaml bundle (always)
    runbook_context: str      # run_book entry for this alert type
    platform_context: str     # steering + config + runbook for LLM prompts

    # Planning
    tasks: list[Task]
    current_task_index: int

    # Execution tracking
    results: dict[str, Any]   # task_id → tool output
    diagnostic_summary: str   # built up as SAFE tasks complete
    destructive_history: list[str]  # ordered list of executed MEDIUM/HIGH/CRITICAL task ids
    replanning_notes: str     # optional notes from analyzer / replans

    # Output
    final_report: str

