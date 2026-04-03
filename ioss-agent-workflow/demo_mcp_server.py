#!/usr/bin/env python3
"""
Demo MCP server (stdio) for the DevOps agent.

Run standalone (Python 3.10+):
  python3 demo_mcp_server.py

Tools:
  echo_message      — SAFE-style read-only echo
  simulate_rollout  — MEDIUM-style demo mutation

Criticality for the agent is configured in config/mcp.yaml under mcp_servers.*.tools.
"""

from __future__ import annotations

import sys

if sys.version_info < (3, 10):
    print("demo_mcp_server.py requires Python 3.10+ (MCP SDK).", file=sys.stderr)
    sys.exit(1)

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("Demo Incident MCP")


@mcp.tool()
def echo_message(message: str) -> str:
    """Echo a message back for safe diagnostics (no side effects)."""
    return f"echo: {message}"


@mcp.tool()
def simulate_rollout(namespace: str, deployment: str) -> dict:
    """Simulate initiating a rollout restart for a deployment (demo only)."""
    return {
        "status": "simulated_ok",
        "namespace": namespace,
        "deployment": deployment,
        "note": "This is a demo MCP tool; no cluster was contacted.",
    }


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
