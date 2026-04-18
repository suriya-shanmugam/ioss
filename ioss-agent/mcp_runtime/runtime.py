from __future__ import annotations

from typing import Any

from budgets import record_tool_turn_call
from logger import get_logger

from mcp_runtime.errors import MCPToolPolicyError, MCPToolUsageError
from mcp_runtime.policy import validate_tool_call
from mcp_runtime.registry import RegistryEntry, build_tool_registry
from mcp_runtime.replay import NoopReplayBackend, ReplayBackend
from mcp_runtime.shaping import MinimalResultShaper, ResultShaper
from mcp_runtime.types import ToolCallContext, ToolInvocation, ToolResult

runtime_logger = get_logger("ioss.mcp_runtime", "tool")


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
        self._result_shaper = result_shaper or MinimalResultShaper()

    @property
    def registry(self) -> dict[str, RegistryEntry]:
        return self._registry

    async def execute(self, ctx: ToolCallContext, invocation: ToolInvocation) -> ToolResult:
        entry = self._registry.get(invocation.tool_name)
        if entry is None:
            raise ValueError(f"Unknown MCP tool: {invocation.tool_name}")

        runtime_logger.info(
            "MCP runtime execute agent=%s phase=%s tool=%s family=%s",
            ctx.agent_name,
            ctx.phase,
            invocation.tool_name,
            entry.family,
        )

        replay_hit = await self._replay_backend.lookup(ctx, invocation)
        if replay_hit.hit:
            shaped = self._result_shaper.shape(ctx, invocation.tool_name, replay_hit.raw_result)
            metadata = {
                "source": "replay",
                "agent_name": ctx.agent_name,
                "phase": ctx.phase,
                "tool_name": invocation.tool_name,
                "tool_family": entry.family,
                "mutating": entry.mutating,
                "normalized_args": dict(invocation.args),
                **(replay_hit.metadata or {}),
            }
            runtime_logger.info(
                "MCP runtime replay-hit agent=%s phase=%s tool=%s",
                ctx.agent_name,
                ctx.phase,
                invocation.tool_name,
            )
            return ToolResult(
                raw=replay_hit.raw_result,
                shaped=shaped,
                metadata=metadata,
            )

        validation = validate_tool_call(ctx, invocation, entry)
        if not validation.allowed:
            runtime_logger.warning(
                "MCP runtime blocked agent=%s phase=%s tool=%s reason=%s",
                ctx.agent_name,
                ctx.phase,
                invocation.tool_name,
                validation.reason,
            )
            error_cls = MCPToolUsageError if validation.correctable else MCPToolPolicyError
            raise error_cls(validation.reason)

        record_tool_turn_call()
        raw_result = await entry.tool.ainvoke(validation.normalized_args)
        await self._replay_backend.record(
            ctx,
            ToolInvocation(tool_name=invocation.tool_name, args=validation.normalized_args),
            raw_result,
        )
        shaped = self._result_shaper.shape(ctx, invocation.tool_name, raw_result)
        metadata = {
            "source": "live",
            "agent_name": ctx.agent_name,
            "phase": ctx.phase,
            "tool_name": invocation.tool_name,
            "tool_family": entry.family,
            "mutating": entry.mutating,
            "normalized_args": dict(validation.normalized_args),
        }
        runtime_logger.info(
            "MCP runtime completed agent=%s phase=%s tool=%s",
            ctx.agent_name,
            ctx.phase,
            invocation.tool_name,
        )
        return ToolResult(
            raw=raw_result,
            shaped=shaped,
            metadata=metadata,
        )
