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


class AgentState(TypedDict):
    """LangGraph state: IncidentBoard flow (queue + insight history + recall)."""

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
