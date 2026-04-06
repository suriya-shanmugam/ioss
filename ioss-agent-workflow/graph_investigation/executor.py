"""Execute the next remediation action: HITL, ledger_fetch, or dispatch_tool."""

from __future__ import annotations

from hitl import ApprovalDecision, ApprovalRequest, request_approval
from investigation.ledger import ExecutionLedger
from tools import dispatch_tool, get_effective_criticality

LEDGER_FETCH_TOOL = "ledger_fetch"


def effective_criticality(tool: str, registry: dict) -> str:
    if tool == LEDGER_FETCH_TOOL:
        return "SAFE"
    return get_effective_criticality(tool, {}, registry)


def hitl_required(tool: str, registry: dict) -> bool:
    return effective_criticality(tool, registry) in ("MEDIUM", "HIGH", "CRITICAL")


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
    """
    Returns (result, args_used). args_used may differ from args after HITL MODIFY.
    """
    work_args = dict(args)
    crit = effective_criticality(tool, registry)
    meta = registry.get(tool)

    if hitl_required(tool, registry):
        req = ApprovalRequest(
            task_id=unique_id[:12],
            tool_name=tool,
            params=work_args,
            criticality=crit,
            criticality_note=meta.criticality_note if meta else "",
            reasoning="Next remediation action chosen by the remediation planner.",
            diagnostic_summary="(See diagnosis_context and execution_ledger_summary in planner context.)",
            consequence_if_rejected="Invocation will be skipped and recorded in the ledger.",
        )
        response = request_approval(req)
        if response.decision == ApprovalDecision.MODIFY:
            work_args = dict(response.modified_params)
        elif response.decision != ApprovalDecision.APPROVE:
            return {"skipped": True, "reason": response.rejection_reason}, work_args

    if tool == LEDGER_FETCH_TOOL:
        return run_ledger_fetch(ledger, work_args), work_args
    return run_dispatch(tool, work_args), work_args
