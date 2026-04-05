"""Run one board task: HITL gate, recall, or dispatch_tool (with $ref resolution)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from hitl import ApprovalDecision, ApprovalRequest, request_approval
from tools import dispatch_tool

if TYPE_CHECKING:
    from incident_board import IncidentBoard
    from incident_board.models import BoardTask


def task_needs_hitl(task: "BoardTask") -> bool:
    return task.criticality in ("MEDIUM", "HIGH", "CRITICAL") and task.tool != "recall"


def approval_request_for_task(task: "BoardTask", registry: dict) -> ApprovalRequest:
    meta = registry.get(task.tool)
    return ApprovalRequest(
        task_id=task.id,
        tool_name=task.tool,
        params=task.args,
        criticality=task.criticality,
        criticality_note=task.criticality_note or (meta.criticality_note if meta else ""),
        reasoning=task.reasoning,
        diagnostic_summary="(IncidentBoard — see insight history in replan prompts.)",
        consequence_if_rejected=task.consequence_if_rejected,
    )


def hitl_outcome_modifies_or_blocks(
    board: "IncidentBoard",
    task: "BoardTask",
    registry: dict,
) -> bool:
    """
    If the human rejects, completes the task with a skip payload and returns True.
    If approve or modify, returns False (caller should run the tool body).
    """
    response = request_approval(approval_request_for_task(task, registry))
    if response.decision == ApprovalDecision.APPROVE:
        return False
    if response.decision == ApprovalDecision.MODIFY:
        task.args = response.modified_params
        return False
    board.complete(
        task,
        {"skipped": True, "reason": response.rejection_reason},
    )
    return True


def run_recall(board: "IncidentBoard", task: "BoardTask") -> dict:
    tid = task.args.get("task_id")
    try:
        raw = board.recall(str(tid)) if tid is not None else None
        return {"task_id": tid, "raw_result": raw}
    except (KeyError, ValueError) as e:
        return {"error": str(e), "task_id": tid}


def run_dispatch(board: "IncidentBoard", task: "BoardTask") -> dict:
    try:
        resolved_args = board.resolve_ref(task.args)
    except (KeyError, ValueError) as e:
        return {"error": f"resolve_ref failed: {e}"}
    print(f"[board executor] Running {task.tool}({resolved_args})...")
    return dispatch_tool(task.tool, resolved_args)


def tool_result_for_task(board: "IncidentBoard", task: "BoardTask") -> dict:
    if task.tool == "recall":
        return run_recall(board, task)
    return run_dispatch(board, task)
