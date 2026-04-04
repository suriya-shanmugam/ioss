"""IncidentBoard data types (no business logic)."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    SKIPPED = "skipped"
    FAILED = "failed"


@dataclass
class BoardTask:
    """One queued or executed unit. `tool` / `args` match incident_board_instructions.md."""

    tool: str
    args: dict[str, Any]
    id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    status: TaskStatus = TaskStatus.PENDING
    result: Optional[Any] = None
    insight: Optional[str] = None
    recall_hint: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    completed_at: Optional[float] = None
    # Extensions for this repo: HITL + planner alignment
    criticality: str = "SAFE"
    description: str = ""
    reasoning: str = ""
    consequence_if_rejected: str = "Task will be skipped."
    criticality_note: str = ""


@dataclass
class IncidentContext:
    incident_id: str
    title: str
    description: str
    severity: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMResponse:
    new_queue: list[BoardTask]
    insight: str
    recall_hint: Optional[str] = None
    resolved: bool = False
