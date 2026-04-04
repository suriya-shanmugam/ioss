"""IncidentBoard — single source of truth for queue + execution history."""

from __future__ import annotations

import json
import time
from typing import Any, Optional

from incident_board.models import BoardTask, IncidentContext, TaskStatus


def _json_safe(obj: Any) -> Any:
    """Round-trip through JSON so LangGraph state stays serializable."""
    try:
        return json.loads(json.dumps(obj, default=str))
    except (TypeError, ValueError):
        return str(obj)


def _task_to_dict(t: BoardTask) -> dict[str, Any]:
    return {
        "id": t.id,
        "tool": t.tool,
        "args": _json_safe(t.args),
        "status": t.status.value,
        "result": _json_safe(t.result) if t.result is not None else None,
        "insight": t.insight,
        "recall_hint": t.recall_hint,
        "created_at": t.created_at,
        "completed_at": t.completed_at,
        "criticality": t.criticality,
        "description": t.description,
        "reasoning": t.reasoning,
        "consequence_if_rejected": t.consequence_if_rejected,
        "criticality_note": t.criticality_note,
    }


def _task_from_dict(d: dict[str, Any]) -> BoardTask:
    return BoardTask(
        id=d["id"],
        tool=d["tool"],
        args=dict(d.get("args") or {}),
        status=TaskStatus(d["status"]),
        result=d.get("result"),
        insight=d.get("insight"),
        recall_hint=d.get("recall_hint"),
        created_at=float(d.get("created_at") or time.time()),
        completed_at=float(d["completed_at"]) if d.get("completed_at") is not None else None,
        criticality=d.get("criticality") or "SAFE",
        description=d.get("description") or "",
        reasoning=d.get("reasoning") or "",
        consequence_if_rejected=d.get("consequence_if_rejected") or "Task will be skipped.",
        criticality_note=d.get("criticality_note") or "",
    )


class IncidentBoard:
    def __init__(self, context: IncidentContext):
        self.context = context
        self.history: list[BoardTask] = []
        self.queue: list[str] = []
        self._index: dict[str, BoardTask] = {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "context": {
                "incident_id": self.context.incident_id,
                "title": self.context.title,
                "description": self.context.description,
                "severity": self.context.severity,
                "metadata": _json_safe(self.context.metadata),
            },
            "history": [_task_to_dict(t) for t in self.history],
            "queue": list(self.queue),
            "index": {tid: _task_to_dict(t) for tid, t in self._index.items()},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IncidentBoard:
        ctx = data["context"]
        board = cls(
            IncidentContext(
                incident_id=ctx["incident_id"],
                title=ctx["title"],
                description=ctx["description"],
                severity=ctx["severity"],
                metadata=dict(ctx.get("metadata") or {}),
            )
        )
        board.queue = list(data.get("queue") or [])
        idx = data.get("index") or {}
        board._index = {tid: _task_from_dict(td) for tid, td in idx.items()}
        board.history = []
        for hd in data.get("history") or []:
            tid = hd["id"]
            if tid not in board._index:
                board._index[tid] = _task_from_dict(hd)
            board.history.append(board._index[tid])
        return board

    def enqueue(self, tasks: list[BoardTask]) -> None:
        for tid in list(self.queue):
            if tid in self._index:
                del self._index[tid]
        self.queue = [t.id for t in tasks]
        for t in tasks:
            t.status = TaskStatus.PENDING
            self._index[t.id] = t

    def start_next(self) -> Optional[BoardTask]:
        if not self.queue:
            return None
        tid = self.queue.pop(0)
        task = self._index[tid]
        task.status = TaskStatus.RUNNING
        return task

    def complete(self, task: BoardTask, result: Any) -> None:
        task.result = result
        task.status = TaskStatus.FAILED if result is None else TaskStatus.DONE
        task.completed_at = time.time()
        self.history.append(task)

    def update_insight(self, task_id: str, insight: str, recall_hint: Optional[str] = None) -> None:
        if task_id not in self._index:
            raise KeyError(task_id)
        t = self._index[task_id]
        t.insight = insight
        t.recall_hint = recall_hint

    def build_llm_input(self, last_task: BoardTask) -> dict[str, Any]:
        return {
            "incident_context": {
                "id": self.context.incident_id,
                "title": self.context.title,
                "description": self.context.description,
                "severity": self.context.severity,
            },
            "history": [
                {
                    "seq": i + 1,
                    "task_id": t.id,
                    "tool": t.tool,
                    "args": _json_safe(t.args),
                    "status": t.status.value,
                    "insight": t.insight or "(insight pending)",
                    "recall_hint": t.recall_hint,
                }
                for i, t in enumerate(self.history)
            ],
            "last_executed": {
                "task_id": last_task.id,
                "tool": last_task.tool,
                "args": _json_safe(last_task.args),
                "result": _json_safe(last_task.result),
            },
            "current_queue": [
                {
                    "task_id": self._index[tid].id,
                    "tool": self._index[tid].tool,
                    "args": _json_safe(self._index[tid].args),
                }
                for tid in self.queue
            ],
        }

    def recall(self, task_id: str) -> Any:
        if task_id not in self._index:
            raise KeyError(task_id)
        t = self._index[task_id]
        if t.result is None:
            raise ValueError(f"Task {task_id} has no raw result")
        return t.result

    def resolve_ref(self, value: Any) -> Any:
        if isinstance(value, str) and value.startswith("$ref:"):
            tid = value[5:]
            return self.recall(tid)
        if isinstance(value, dict):
            return {k: self.resolve_ref(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.resolve_ref(v) for v in value]
        return value
