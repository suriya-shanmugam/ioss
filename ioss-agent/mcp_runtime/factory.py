from __future__ import annotations

from typing import Any, Callable, Sequence

from langchain_core.tools import BaseTool
from pydantic import Field

from mcp_runtime.policy import build_kubernetes_execution_policy
from mcp_runtime.providers.kubernetes import (
    KUBERNETES_ANALYSIS_TOOL_NAMES,
    KUBERNETES_REMEDIATION_TOOL_NAMES,
)
from mcp_runtime.providers.loki import LOG_TOOL_NAMES
from mcp_runtime.providers.prometheus import METRICS_TOOL_NAMES
from mcp_runtime.runtime import MCPToolRuntime
from mcp_runtime.types import ToolCallContext, ToolInvocation
from models import AnalysisContext


def build_tools_for_agent(
    *,
    agent_name: str,
    tools: list[Any],
    context: AnalysisContext | None = None,
    runtime: MCPToolRuntime | None = None,
) -> list[BaseTool]:
    runtime = runtime or MCPToolRuntime(tools)
    phase = "remediation" if context and context.remediate else "analysis"
    allowed_names = _allowed_tool_names(agent_name, phase)
    kubernetes_policy = build_kubernetes_execution_policy(context)

    def _context_factory() -> ToolCallContext:
        return ToolCallContext(
            agent_name=agent_name,
            phase=phase,
            kubernetes_policy=kubernetes_policy,
        )

    wrapped = []
    for tool_name in sorted(allowed_names):
        entry = runtime.registry.get(tool_name)
        if entry is None:
            continue
        wrapped.append(
            GuardedMCPTool(
                runtime=runtime,
                context_factory=_context_factory,
                name=entry.name,
                description=entry.description or f"Guarded MCP tool {entry.name}",
                args_schema=entry.args_schema,
            )
        )
    return wrapped


def _allowed_tool_names(agent_name: str, phase: str) -> Sequence[str]:
    if agent_name == "LogAgent":
        return LOG_TOOL_NAMES
    if agent_name == "MetricsAgent":
        return METRICS_TOOL_NAMES
    if agent_name == "KubernetesAgent":
        if phase == "remediation":
            return KUBERNETES_ANALYSIS_TOOL_NAMES | KUBERNETES_REMEDIATION_TOOL_NAMES
        return KUBERNETES_ANALYSIS_TOOL_NAMES
    return ()


class GuardedMCPTool(BaseTool):
    """LangChain tool wrapper that routes calls through MCPToolRuntime."""

    name: str
    description: str
    args_schema: Any = Field(default=None, exclude=True)
    runtime: MCPToolRuntime = Field(exclude=True)
    context_factory: Callable[[], ToolCallContext] = Field(exclude=True)

    def _run(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError("GuardedMCPTool only supports async invocation.")

    async def _arun(self, *args: Any, **kwargs: Any) -> Any:
        payload = _payload_from_args(args, kwargs)
        result = await self.runtime.execute(
            self.context_factory(),
            ToolInvocation(tool_name=self.name, args=payload),
        )
        return result.shaped


def _payload_from_args(args: tuple[Any, ...], kwargs: dict[str, Any]) -> dict[str, Any]:
    if kwargs:
        return dict(kwargs)
    if len(args) == 1 and isinstance(args[0], dict):
        return dict(args[0])
    if not args:
        return {}
    raise ValueError(f"Unsupported tool invocation payload: args={args!r}")
