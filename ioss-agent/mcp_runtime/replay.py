from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from mcp_runtime.types import ToolCallContext, ToolInvocation


@dataclass(frozen=True)
class ReplayLookupResult:
    hit: bool
    raw_result: Any = None
    metadata: dict[str, Any] | None = None


class ReplayBackend:
    """Scaffolding for record/replay support.

    Phase 1 keeps replay disabled. This interface exists so runtime wiring can
    be introduced now without coupling future replay behavior to agent code.
    """

    async def lookup(
        self,
        _ctx: ToolCallContext,
        _invocation: ToolInvocation,
    ) -> ReplayLookupResult:
        return ReplayLookupResult(hit=False)

    async def record(
        self,
        _ctx: ToolCallContext,
        _invocation: ToolInvocation,
        _raw_result: Any,
        *,
        _error: str | None = None,
    ) -> None:
        return None


class NoopReplayBackend(ReplayBackend):
    """Default replay backend used until replay behavior is implemented."""
