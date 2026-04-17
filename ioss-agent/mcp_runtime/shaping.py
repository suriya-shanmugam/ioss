from __future__ import annotations

from typing import Any

from mcp_runtime.types import ToolCallContext


class ResultShaper:
    """Scaffolding for model-facing result shaping.

    Phase 1 returns raw results unchanged. Family-specific shaping can be added
    later without changing the runtime or guarded tool wrappers.
    """

    def shape(self, _ctx: ToolCallContext, _tool_name: str, raw_result: Any) -> Any:
        return raw_result


class NoopResultShaper(ResultShaper):
    """Default shaper used until tool-family shaping is implemented."""
