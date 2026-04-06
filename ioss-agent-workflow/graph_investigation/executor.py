"""Execute the next remediation action through the remediation tool dispatcher."""

from __future__ import annotations

from investigation.ledger import ExecutionLedger
from tools import dispatch_tool

LEDGER_FETCH_TOOL = "ledger_fetch"


def run_ledger_fetch(ledger: ExecutionLedger, args: dict) -> dict:
    uid = args.get("unique_id")
    try:
        raw = ledger.fetch_result(str(uid)) if uid is not None else None
        return {"unique_id": uid, "raw_result": raw}
    except KeyError as e:
        return {"error": str(e), "unique_id": uid}


def run_dispatch(tool: str, args: dict) -> dict:
    print(f"[remediation] Running {tool}({args})...")
    return dispatch_tool(tool, args)


def execute_next_invocation(
    *,
    unique_id: str,
    tool: str,
    args: dict,
    registry: dict,
    ledger: ExecutionLedger,
) -> tuple[dict, dict]:
    """Returns (result, args_used)."""
    _ = unique_id, registry
    work_args = dict(args)
    if tool == LEDGER_FETCH_TOOL:
        return run_ledger_fetch(ledger, work_args), work_args
    return run_dispatch(tool, work_args), work_args
