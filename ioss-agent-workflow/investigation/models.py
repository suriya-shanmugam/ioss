"""Domain types for InvestigationPlan + ExecutionLedger + NextInvocation flow."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional


def new_unique_id() -> str:
    """Runtime-only id for a single executed invocation (ledger key)."""
    return uuid.uuid4().hex


@dataclass
class PlannedStep:
    """Whiteboard entry only — not executed until chosen as NextInvocation."""

    tool: str
    args: dict[str, Any]
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"tool": self.tool, "args": dict(self.args), "note": self.note}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> PlannedStep:
        return cls(
            tool=str(d["tool"]),
            args=dict(d.get("args") or {}),
            note=str(d.get("note") or ""),
        )


@dataclass
class LedgerEntry:
    """One executed tool call; insight filled on the planner turn after execution."""

    unique_id: str
    tool: str
    args: dict[str, Any]
    result: Any
    insight: str = ""
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "unique_id": self.unique_id,
            "tool": self.tool,
            "args": dict(self.args),
            "result": self.result,
            "insight": self.insight,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> LedgerEntry:
        return cls(
            unique_id=str(d["unique_id"]),
            tool=str(d["tool"]),
            args=dict(d.get("args") or {}),
            result=d.get("result"),
            insight=str(d.get("insight") or ""),
            created_at=float(d.get("created_at") or time.time()),
        )


@dataclass
class PlannerTurn:
    """Parsed LLM output for one planner cycle."""

    insight_for_last_step: Optional[str]
    investigation_plan: list[PlannedStep]
    next_invocation: Optional[dict[str, Any]]
    diagnosis_complete: bool
