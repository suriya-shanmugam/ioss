from __future__ import annotations


class MCPToolRuntimeError(Exception):
    """Base class for runtime-level MCP tool execution errors."""


class MCPToolPolicyError(PermissionError, MCPToolRuntimeError):
    """Raised when a tool call is blocked by execution policy."""


class MCPToolUsageError(ValueError, MCPToolRuntimeError):
    """Raised when a tool call is invalid but potentially correctable."""

