"""Execute the next remediation action through the remediation tool dispatcher."""

from __future__ import annotations

import json

from execution_policy import execution_policy_from_state
from investigation.ledger import ExecutionLedger
from langfuse_tracing import start_observation
from tool_guardrails import validate_kubernetes_tool_call
from tools import dispatch_tool

LEDGER_FETCH_TOOL = "ledger_fetch"


def run_ledger_fetch(ledger: ExecutionLedger, args: dict) -> dict:
    uid = args.get("unique_id")
    try:
        raw = ledger.fetch_result(str(uid)) if uid is not None else None
        return {"unique_id": uid, "raw_result": raw}
    except KeyError as e:
        return {"error": str(e), "unique_id": uid}


def _normalize_args(tool: str, args: dict) -> dict:
    """Ensure tool args meet MCP contract requirements."""
    if tool == "mcp:kubernetes:resources_create_or_update":
        resource = args.get("resource")
        if isinstance(resource, dict):
            args = dict(args)
            args["resource"] = json.dumps(resource)
    return args


def run_dispatch(tool: str, args: dict) -> dict:
    args = _normalize_args(tool, args)
    with start_observation(
        "ioss.remediation.tool_dispatch",
        metadata={"tool": tool},
        input_payload=args,
    ):
        print(f"[remediation] Running {tool}({args})...")
        return dispatch_tool(tool, args)


def execute_next_invocation(
    *,
    unique_id: str,
    tool: str,
    args: dict,
    registry: dict,
    ledger: ExecutionLedger,
    state: dict | None = None,
) -> tuple[dict, dict]:
    """Returns (result, args_used)."""
    _ = unique_id, registry
    work_args = dict(args)
    if tool == LEDGER_FETCH_TOOL:
        return run_ledger_fetch(ledger, work_args), work_args
    validation = validate_kubernetes_tool_call(
        tool,
        work_args,
        execution_policy_from_state(state or {}),
    )
    if not validation.allowed:
        return {
            "blocked_by_policy": True,
            "reason": validation.reason,
            "tool": tool,
            "params": work_args,
        }, work_args
    work_args = validation.normalized_params
    return run_dispatch(tool, work_args), work_args
