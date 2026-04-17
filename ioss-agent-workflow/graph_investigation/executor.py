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


def _has_attempted_patch(ledger: ExecutionLedger) -> bool:
    """Return True if resources_create_or_update has been called at least once."""
    return any(
        e.tool == "mcp:kubernetes:resources_create_or_update"
        for e in ledger.entries
    )


_PVC_FULL_KEYWORDS = frozenset({
    "pvcfull", "pvc-full", "pvc full", "pvc-filler",
    "disk full", "no space left", "volume full", "storage full",
    "diskpressure", "disk pressure",
})


def _is_pvc_full_scenario(state: dict) -> bool:
    dc = state.get("diagnosis_context") or {}
    texts = [
        dc.get("incident_summary") or "",
        (dc.get("hypothesis") or {}).get("statement") or "",
        (dc.get("hypothesis") or {}).get("category") or "",
    ]
    combined = " ".join(texts).lower()
    return any(kw in combined for kw in _PVC_FULL_KEYWORDS)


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

    # For OOMKilled-style faults the runbook mandates SSA patches before exec fallback.
    # Enforce this ordering: pods_exec is only permitted after at least one
    # resources_create_or_update has been attempted. This prevents the agent from
    # skipping the primary SSA path and jumping straight to the exec fallback.
    # PVCFull is exempt: its runbook requires pods_exec first (delete fill file),
    # then SSA later (remove sidecar). Applying the guard there makes it irresolvable.
    if tool == "mcp:kubernetes:pods_exec" and not _has_attempted_patch(ledger):
        if not _is_pvc_full_scenario(state or {}):
            return {
                "isError": True,
                "error": (
                    "pods_exec is not permitted as the first remediation action. "
                    "You must first attempt the SSA remediation path using "
                    "mcp:kubernetes:resources_create_or_update to patch the Deployment. "
                    "Only fall back to pods_exec if the SSA approach is fully exhausted."
                ),
                "tool": tool,
                "params": work_args,
            }, work_args

    validation = validate_kubernetes_tool_call(
        tool,
        work_args,
        execution_policy_from_state(state or {}),
    )
    if not validation.allowed:
        if validation.correctable:
            # Correctable usage errors (e.g. wrong argument type) are surfaced as
            # retryable tool errors so the planner can fix and retry. They must NOT
            # terminate the session the way security-sensitive blocks do.
            return {
                "isError": True,
                "error": validation.reason,
                "tool": tool,
                "params": work_args,
            }, work_args
        return {
            "blocked_by_policy": True,
            "reason": validation.reason,
            "tool": tool,
            "params": work_args,
        }, work_args
    work_args = validation.normalized_params
    return run_dispatch(tool, work_args), work_args
