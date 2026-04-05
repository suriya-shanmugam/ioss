"""
Typed models shared across the agent code.
"""

from __future__ import annotations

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
    """LangGraph state: InvestigationPlan (whiteboard) + ExecutionLedger + NextInvocation."""

    alert: dict
    config_context: str
    runbook_context: str
    platform_context: str
    tool_registry: dict[str, Any]
    investigation_plan: list[dict[str, Any]]
    execution_ledger: dict[str, Any]
    next_invocation: dict[str, Any] | None
    diagnosis_complete: bool
    last_execution: dict[str, Any] | None
    investigation_step_count: int
    investigation_max_steps: int
    session_stuck_reason: str
    final_report: str
