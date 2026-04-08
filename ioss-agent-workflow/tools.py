from __future__ import annotations

"""tools.py — Kubernetes remediation tools backed by the real Kubernetes MCP server."""

import json
from pathlib import Path

from mcp_bridge import call_mcp_tool, discover_mcp_tools, parse_mcp_agent_tool_name
from state import ToolMeta

REPO_ROOT = Path(__file__).parent

_VALID_CRITICALITY = frozenset({"SAFE", "MEDIUM", "HIGH", "CRITICAL"})


def _is_allowed_remediation_tool(tool_name: str) -> bool:
    parsed = parse_mcp_agent_tool_name(tool_name)
    if not parsed:
        return False
    server_id, _ = parsed
    return server_id == "kubernetes"


def build_effective_tool_registry(repo_root: Path | None = None) -> dict[str, ToolMeta]:
    discovered = discover_mcp_tools(repo_root or REPO_ROOT)
    return {
        tool_name: meta
        for tool_name, meta in discovered.items()
        if _is_allowed_remediation_tool(tool_name)
    }


def get_effective_criticality(
    tool_name: str,
    params: dict | None = None,
    registry: dict[str, ToolMeta] | None = None,
) -> str:
    _ = params
    reg = registry if registry is not None else build_effective_tool_registry()
    meta = reg.get(tool_name)
    if not meta:
        return "SAFE"
    level = str(meta.criticality or "SAFE").strip().upper()
    return level if level in _VALID_CRITICALITY else "SAFE"


def _normalize_params(tool_name: str, params: dict) -> dict:
    """Coerce params to match what the MCP server actually expects."""
    parsed = parse_mcp_agent_tool_name(tool_name)
    if not parsed:
        return params
    _, mcp_tool = parsed
    if mcp_tool == "resources_create_or_update":
        resource = params.get("resource")
        if isinstance(resource, dict):
            params = {**params, "resource": json.dumps(resource)}
        # Coerce force to bool in case the LLM passes it as a string
        force = params.get("force")
        if isinstance(force, str):
            params = {**params, "force": force.lower() not in ("false", "0", "")}
    return params


def dispatch_tool(tool_name: str, params: dict) -> dict:
    """Execute a remediation tool through the configured Kubernetes MCP server."""
    if not _is_allowed_remediation_tool(tool_name):
        return {"error": f"Unknown or disallowed remediation tool: {tool_name}"}
    return call_mcp_tool(REPO_ROOT, tool_name, _normalize_params(tool_name, params))
