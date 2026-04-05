"""ExecutionLedger — append-only executed invocations + insight updates + fetch by id."""

from __future__ import annotations

import json
from typing import Any

from .models import LedgerEntry


def _json_safe(obj: Any) -> Any:
    try:
        return json.loads(json.dumps(obj, default=str))
    except (TypeError, ValueError):
        return str(obj)


class ExecutionLedger:
    def __init__(self, entries: list[LedgerEntry] | None = None):
        self.entries: list[LedgerEntry] = list(entries or [])

    def append(self, entry: LedgerEntry) -> None:
        self.entries.append(entry)

    def update_insight(self, unique_id: str, insight: str) -> None:
        for e in self.entries:
            if e.unique_id == unique_id:
                e.insight = insight
                return
        raise KeyError(f"No ledger entry for unique_id={unique_id!r}")

    def summary_for_llm(self) -> list[dict[str, Any]]:
        """Compact history: ids + insights only (no raw results)."""
        return [
            {
                "unique_id": e.unique_id,
                "tool": e.tool,
                "insight": e.insight if e.insight.strip() else "(insight pending)",
            }
            for e in self.entries
        ]

    def fetch_result(self, unique_id: str) -> Any:
        for e in self.entries:
            if e.unique_id == unique_id:
                return e.result
        raise KeyError(f"No ledger entry for unique_id={unique_id!r}")

    def to_dict(self) -> dict[str, Any]:
        return {"entries": [_json_safe(e.to_dict()) for e in self.entries]}

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> ExecutionLedger:
        if not data:
            return cls()
        raw = data.get("entries") or []
        entries: list[LedgerEntry] = []
        for x in raw:
            if isinstance(x, dict):
                entries.append(LedgerEntry.from_dict(x))
        return cls(entries)
