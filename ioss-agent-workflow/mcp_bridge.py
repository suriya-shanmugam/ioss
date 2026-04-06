"""
MCP client: discover tools from configured servers and invoke them.

Transports (see config/mcp.yaml):
  - stdio: local subprocess (command/args/cwd)
  - sse:   remote server (url, optional headers / timeouts)

Tool naming: mcp:<server_id>:<mcp_tool_name>

Requires Python 3.10+ and the `mcp` package; otherwise discovery returns an empty map.
"""

from __future__ import annotations

import asyncio
import os
import re
import sys
from pathlib import Path
from typing import Any

from models import ToolMeta

_MCP_SDK_OK: bool | None = None


def _mcp_sdk_available() -> bool:
    global _MCP_SDK_OK
    if _MCP_SDK_OK is not None:
        return _MCP_SDK_OK
    try:
        import mcp  # noqa: F401

        _MCP_SDK_OK = True
    except ImportError:
        _MCP_SDK_OK = False
    return _MCP_SDK_OK


def load_mcp_servers_yaml(repo_root: Path) -> dict[str, Any]:
    try:
        import yaml
    except ImportError as e:
        raise ImportError("PyYAML is required to load config/mcp.yaml.") from e
    path = repo_root / "config" / "mcp.yaml"
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text()) or {}
    data = _expand_env_vars(data)
    return data.get("mcp_servers") or {}


_ENV_VAR_PATTERN = re.compile(r"\$\{([A-Z0-9_]+)(?::-([^}]*))?\}")


def _expand_env_string(value: str) -> str:
    def _replace(match: re.Match[str]) -> str:
        env_name = match.group(1)
        default = match.group(2)
        return os.getenv(env_name, default or "")

    return _ENV_VAR_PATTERN.sub(_replace, value)


def _expand_env_vars(value: Any) -> Any:
    if isinstance(value, str):
        return _expand_env_string(value)
    if isinstance(value, list):
        return [_expand_env_vars(item) for item in value]
    if isinstance(value, dict):
        return {key: _expand_env_vars(item) for key, item in value.items()}
    return value


def mcp_agent_tool_name(server_id: str, mcp_tool_name: str) -> str:
    return f"mcp:{server_id}:{mcp_tool_name}"


def parse_mcp_agent_tool_name(tool_name: str) -> tuple[str, str] | None:
    if not tool_name.startswith("mcp:"):
        return None
    parts = tool_name.split(":", 2)
    if len(parts) != 3 or not parts[1] or not parts[2]:
        return None
    return parts[1], parts[2]


def _schema_property_keys(schema: dict[str, Any] | None) -> list[str]:
    if not schema or not isinstance(schema, dict):
        return []
    props = schema.get("properties")
    if not isinstance(props, dict):
        return []
    return list(props.keys())


def _tool_input_schema_as_dict(raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw
    md = getattr(raw, "model_dump", None)
    if callable(md):
        try:
            out = md()
            return out if isinstance(out, dict) else None
        except Exception:
            return None
    return None


async def _list_tools_to_registry(
    session: Any,
    server_id: str,
    tool_overrides: dict[str, Any],
) -> dict[str, ToolMeta]:
    listed = await session.list_tools()
    out: dict[str, ToolMeta] = {}
    for t in getattr(listed, "tools", None) or []:
        name = getattr(t, "name", None)
        if not name:
            continue
        full = mcp_agent_tool_name(server_id, name)
        ov = tool_overrides.get(name) or {}
        desc = (getattr(t, "description", None) or "").strip() or f"MCP tool {name} from {server_id}"
        base = ov.get("base_criticality", ov.get("criticality", "MEDIUM"))
        note = ov.get("criticality_note", "")
        params = _schema_property_keys(_tool_input_schema_as_dict(getattr(t, "inputSchema", None)))
        out[full] = ToolMeta(
            name=full,
            description=f"[MCP {server_id}] {desc}",
            criticality=str(base).upper(),
            params=params,
            criticality_note=note,
        )
    return out


async def _discover_one_server(
    repo_root: Path,
    server_id: str,
    server_cfg: dict[str, Any],
) -> dict[str, ToolMeta]:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    transport = (server_cfg.get("transport") or "stdio").strip().lower()
    tool_overrides = server_cfg.get("tools") or {}

    if transport == "sse":
        from mcp.client.sse import sse_client

        url = server_cfg.get("url")
        if not url or not isinstance(url, str):
            raise ValueError(f"SSE server '{server_id}' requires a string 'url'")
        headers = server_cfg.get("headers")
        if headers is not None and not isinstance(headers, dict):
            headers = None
        timeout = float(server_cfg.get("timeout", 5.0))
        sse_read_timeout = float(server_cfg.get("sse_read_timeout", 300.0))
        async with sse_client(
            url=url,
            headers=headers,
            timeout=timeout,
            sse_read_timeout=sse_read_timeout,
        ) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await _list_tools_to_registry(session, server_id, tool_overrides)

    if transport != "stdio":
        raise ValueError(f"Unknown MCP transport '{transport}' for server '{server_id}' (use stdio or sse)")

    cmd = server_cfg.get("command") or "python3"
    args = list(server_cfg.get("args") or [])
    cwd = server_cfg.get("cwd") or str(repo_root)
    env = server_cfg.get("env")
    sp = StdioServerParameters(command=cmd, args=args, cwd=cwd, env=env)

    async with stdio_client(sp) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            return await _list_tools_to_registry(session, server_id, tool_overrides)


async def _discover_all(repo_root: Path) -> dict[str, ToolMeta]:
    servers = load_mcp_servers_yaml(repo_root)
    merged: dict[str, ToolMeta] = {}
    for sid, cfg in servers.items():
        if not isinstance(cfg, dict):
            continue
        if not cfg.get("enabled", True):
            continue
        try:
            part = await _discover_one_server(repo_root, sid, cfg)
            merged.update(part)
        except Exception as e:
            print(f"[mcp] Warning: could not discover tools for server '{sid}': {e}")
    return merged


def discover_mcp_tools(repo_root: Path) -> dict[str, ToolMeta]:
    if sys.version_info < (3, 10):
        print(
            "[mcp] MCP tools require Python 3.10+ (this interpreter is "
            f"{sys.version_info.major}.{sys.version_info.minor}). Skipping MCP."
        )
        return {}
    if not _mcp_sdk_available():
        print("[mcp] `mcp` package not available; skipping MCP tool discovery.")
        return {}
    return asyncio.run(_discover_all(repo_root))


async def _call_tool_async(
    repo_root: Path,
    server_id: str,
    mcp_tool_name: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    servers = load_mcp_servers_yaml(repo_root)
    server_cfg = servers.get(server_id)
    if not isinstance(server_cfg, dict):
        return {"error": f"Unknown MCP server id: {server_id}"}

    transport = (server_cfg.get("transport") or "stdio").strip().lower()

    async def _run_call(read: Any, write: Any) -> dict[str, Any]:
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(mcp_tool_name, arguments=params)
            return mcp_call_tool_result_to_dict(result)

    if transport == "sse":
        from mcp.client.sse import sse_client

        url = server_cfg.get("url")
        if not url or not isinstance(url, str):
            return {"error": f"SSE server '{server_id}' requires 'url' in config/mcp.yaml"}
        headers = server_cfg.get("headers")
        if headers is not None and not isinstance(headers, dict):
            headers = None
        timeout = float(server_cfg.get("timeout", 5.0))
        sse_read_timeout = float(server_cfg.get("sse_read_timeout", 300.0))
        async with sse_client(
            url=url,
            headers=headers,
            timeout=timeout,
            sse_read_timeout=sse_read_timeout,
        ) as (read, write):
            return await _run_call(read, write)

    if transport != "stdio":
        return {"error": f"Unknown MCP transport '{transport}' for server '{server_id}'"}

    cmd = server_cfg.get("command") or "python3"
    args = list(server_cfg.get("args") or [])
    cwd = server_cfg.get("cwd") or str(repo_root)
    env = server_cfg.get("env")
    sp = StdioServerParameters(command=cmd, args=args, cwd=cwd, env=env)

    async with stdio_client(sp) as (read, write):
        return await _run_call(read, write)


def mcp_call_tool_result_to_dict(result: Any) -> dict[str, Any]:
    blocks: list[dict[str, Any]] = []
    for c in getattr(result, "content", []) or []:
        ctype = getattr(c, "type", None) or "text"
        if ctype == "text":
            blocks.append({"type": "text", "text": getattr(c, "text", "")})
        else:
            blocks.append({"type": str(ctype), "data": str(c)})
    is_error = bool(getattr(result, "isError", False))
    return {"mcp": True, "isError": is_error, "content": blocks}


def call_mcp_tool(repo_root: Path, agent_tool_name: str, params: dict[str, Any]) -> dict[str, Any]:
    parsed = parse_mcp_agent_tool_name(agent_tool_name)
    if not parsed:
        return {"error": f"Invalid MCP tool name: {agent_tool_name}"}
    server_id, mcp_tool_name = parsed
    if sys.version_info < (3, 10):
        return {"error": "MCP tools require Python 3.10+"}
    if not _mcp_sdk_available():
        return {"error": "mcp package not installed"}

    try:
        return asyncio.run(_call_tool_async(repo_root, server_id, mcp_tool_name, params))
    except Exception as e:
        return {"error": f"MCP call failed: {e}"}


def mcp_tool_summary_lines(mcp_registry: dict[str, ToolMeta]) -> str:
    if not mcp_registry:
        return ""
    lines = ["## MCP tools (stdio / SSE)", ""]
    for name, meta in sorted(mcp_registry.items()):
        lines.append(
            f"- `{name}`: {meta.description} "
            f"(base criticality: {meta.criticality}; note: {meta.criticality_note or '—'})"
        )
    lines.append("")
    return "\n".join(lines)
