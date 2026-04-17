from __future__ import annotations

from typing import Any

from mcp_runtime.policy import validate_tool_call
from mcp_runtime.registry import RegistryEntry, build_tool_registry
from mcp_runtime.replay import NoopReplayBackend, ReplayBackend
from mcp_runtime.shaping import NoopResultShaper, ResultShaper
from mcp_runtime.types import ToolCallContext, ToolInvocation, ToolResult


class MCPToolRuntime:
    """Single execution boundary for MCP tool calls."""

    def __init__(
        self,
        tools: list[Any],
        *,
        replay_backend: ReplayBackend | None = None,
        result_shaper: ResultShaper | None = None,
    ):
        self._registry = build_tool_registry(tools)
        self._replay_backend = replay_backend or NoopReplayBackend()
        self._result_shaper = result_shaper or NoopResultShaper()

    @property
    def registry(self) -> dict[str, RegistryEntry]:
        return self._registry

    async def execute(self, ctx: ToolCallContext, invocation: ToolInvocation) -> ToolResult:
        entry = self._registry.get(invocation.tool_name)
        if entry is None:
            raise ValueError(f"Unknown MCP tool: {invocation.tool_name}")

        replay_hit = await self._replay_backend.lookup(ctx, invocation)
        if replay_hit.hit:
            shaped = self._result_shaper.shape(ctx, invocation.tool_name, replay_hit.raw_result)
            return ToolResult(
                raw=replay_hit.raw_result,
                shaped=shaped,
                metadata={"source": "replay", **(replay_hit.metadata or {})},
            )

        validation = validate_tool_call(ctx, invocation, entry)
        if not validation.allowed:
            error_cls = ValueError if validation.correctable else PermissionError
            raise error_cls(validation.reason)

        raw_result = await entry.tool.ainvoke(validation.normalized_args)
        await self._replay_backend.record(
            ctx,
            ToolInvocation(tool_name=invocation.tool_name, args=validation.normalized_args),
            raw_result,
        )
        shaped = self._result_shaper.shape(ctx, invocation.tool_name, raw_result)
        return ToolResult(
            raw=raw_result,
            shaped=shaped,
            metadata={"source": "live"},
        )
