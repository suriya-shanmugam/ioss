from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from mcp_runtime.providers.kubernetes import KUBERNETES_TOOL_NAMES, is_mutating_tool
from mcp_runtime.providers.loki import LOG_TOOL_NAMES
from mcp_runtime.providers.prometheus import METRICS_TOOL_NAMES

ToolFamily = Literal["loki", "prometheus", "kubernetes", "unknown"]


@dataclass(frozen=True)
class RegistryEntry:
    name: str
    tool: Any
    family: ToolFamily
    mutating: bool
    description: str = ""
    args_schema: Any = None


def classify_tool_family(tool_name: str) -> ToolFamily:
    if tool_name in LOG_TOOL_NAMES:
        return "loki"
    if tool_name in METRICS_TOOL_NAMES:
        return "prometheus"
    if tool_name in KUBERNETES_TOOL_NAMES:
        return "kubernetes"
    return "unknown"


def build_tool_registry(tools: list[Any]) -> dict[str, RegistryEntry]:
    return {
        tool.name: RegistryEntry(
            name=tool.name,
            tool=tool,
            family=classify_tool_family(tool.name),
            mutating=is_mutating_tool(tool.name),
            description=(getattr(tool, "description", None) or "").strip(),
            args_schema=getattr(tool, "args_schema", None),
        )
        for tool in tools
    }
