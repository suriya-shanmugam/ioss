"""
Typed models shared across the agent code.
"""

from dataclasses import dataclass
from typing import Any

from typing_extensions import TypedDict


@dataclass
class ToolMeta:
    name: str
    description: str
    criticality: str  # SAFE | MEDIUM | HIGH | CRITICAL
    params: list[str]
    criticality_note: str = ""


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


class BoardAgentState(TypedDict):
    """LangGraph state for the IncidentBoard resolution flow (queue + insight history)."""

    alert: dict
    config_context: str
    runbook_context: str
    platform_context: str
    tool_registry: dict[str, Any]
    board: dict[str, Any]
    board_last_completed_id: str
    board_resolved: bool
    board_step_count: int
    board_max_steps: int
    board_stuck_reason: str
    final_report: str


class AgentState(TypedDict):
    # Inputs
    alert: dict               # raw Grafana alert payload
    config_context: str       # config/*.yaml bundle (always)
    runbook_context: str      # run_book entry for this alert type
    platform_context: str     # agent_mission.md + config + runbook for LLM prompts
    tool_registry: dict[str, Any]  # builtins + MCP tools (ToolMeta values), filled in load_context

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

