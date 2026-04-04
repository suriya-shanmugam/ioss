"""LangGraph nodes for IncidentBoard flow (queue + insights + recall)."""

from __future__ import annotations

import json
import uuid

from hitl import ApprovalDecision, ApprovalRequest, request_approval
from incident_board import IncidentBoard, parse_llm_response
from incident_board.models import IncidentContext
from incident_board.prompts import BOARD_INITIAL_SYSTEM, BOARD_REPLAN_SYSTEM
from llm_factory import make_llm
from models import BoardAgentState
from prompts import REPORT_PROMPT
from tools import dispatch_tool, get_effective_criticality


def _tool_list_lines(reg: dict) -> str:
    return "\n".join(
        f"- {name}: {meta.description} (base criticality: {meta.criticality})"
        for name, meta in sorted(reg.items(), key=lambda kv: kv[0])
    )


def _incident_context_from_alert(alert: dict) -> IncidentContext:
    return IncidentContext(
        incident_id=str(alert.get("fingerprint") or alert.get("alertname") or "unknown"),
        title=str(alert.get("alertname") or "Incident"),
        description=str(alert.get("description") or alert.get("summary") or ""),
        severity=str(alert.get("severity") or "unknown"),
        metadata=dict(alert),
    )


def _resolve_board_criticality(task_tool: str, args: dict, llm_level: str, reg: dict) -> str:
    if task_tool == "recall":
        return "SAFE"
    effective = get_effective_criticality(task_tool, args, reg)
    level_order = {"SAFE": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
    return (
        effective
        if level_order.get(effective, 1) >= level_order.get(str(llm_level).upper(), 1)
        else str(llm_level).upper()
    )


def board_seed_plan(state: BoardAgentState) -> BoardAgentState:
    state["board_stuck_reason"] = ""
    ctx = _incident_context_from_alert(state["alert"])
    board = IncidentBoard(ctx)
    llm = make_llm()
    reg = state["tool_registry"]
    user_payload = {
        "tool_list": _tool_list_lines(reg),
        "incident_context": {
            "alert": state["alert"],
            "platform_context": state["platform_context"],
        },
    }
    prompt = BOARD_INITIAL_SYSTEM.strip() + "\n\nUser message (JSON):\n" + json.dumps(user_payload, indent=2)
    print("\n[board seed] Asking LLM for initial queue...")
    response = llm.invoke(prompt)
    raw = response.content if hasattr(response, "content") else str(response)
    try:
        parsed = parse_llm_response(raw, id_factory=lambda: str(uuid.uuid4())[:8])
    except ValueError as e:
        state["board_stuck_reason"] = f"Initial plan parse error: {e}"
        state["board"] = board.to_dict()
        return state

    for t in parsed.new_queue:
        t.criticality = _resolve_board_criticality(t.tool, t.args, t.criticality, reg)

    if not parsed.new_queue:
        if parsed.resolved:
            state["board_resolved"] = True
            state["board"] = board.to_dict()
            return state
        state["board_stuck_reason"] = "Initial plan returned an empty queue."
        state["board"] = board.to_dict()
        return state

    board.enqueue(parsed.new_queue)
    state["board"] = board.to_dict()
    state["board_resolved"] = bool(parsed.resolved)
    return state


def board_execute_step(state: BoardAgentState) -> BoardAgentState:
    board = IncidentBoard.from_dict(state["board"])
    task = board.start_next()
    if task is None:
        state["board"] = board.to_dict()
        if not state.get("board_stuck_reason"):
            state["board_stuck_reason"] = "Executor reached an empty queue unexpectedly."
        return state

    reg = state["tool_registry"]
    print(f"\n[board executor] Task {task.id}: {task.description or task.tool}")
    print(f"                 Tool: {task.tool} | Criticality: {task.criticality}")

    task.criticality = _resolve_board_criticality(task.tool, task.args, task.criticality, reg)

    needs_approval = task.criticality in ("MEDIUM", "HIGH", "CRITICAL") and task.tool != "recall"

    if needs_approval:
        meta = reg.get(task.tool)
        req = ApprovalRequest(
            task_id=task.id,
            tool_name=task.tool,
            params=task.args,
            criticality=task.criticality,
            criticality_note=task.criticality_note or (meta.criticality_note if meta else ""),
            reasoning=task.reasoning,
            diagnostic_summary="(IncidentBoard — see insight history in replan prompts.)",
            consequence_if_rejected=task.consequence_if_rejected,
        )
        response = request_approval(req)
        if response.decision == ApprovalDecision.APPROVE:
            pass
        elif response.decision == ApprovalDecision.MODIFY:
            task.args = response.modified_params
        else:
            board.complete(
                task,
                {"skipped": True, "reason": response.rejection_reason},
            )
            state["board"] = board.to_dict()
            state["board_last_completed_id"] = task.id
            return state

    if task.tool == "recall":
        tid = task.args.get("task_id")
        try:
            raw = board.recall(str(tid)) if tid is not None else None
            result = {"task_id": tid, "raw_result": raw}
        except (KeyError, ValueError) as e:
            result = {"error": str(e), "task_id": tid}
    else:
        try:
            resolved_args = board.resolve_ref(task.args)
        except (KeyError, ValueError) as e:
            resolved_args = task.args
            result = {"error": f"resolve_ref failed: {e}"}
        else:
            print(f"[board executor] Running {task.tool}({resolved_args})...")
            result = dispatch_tool(task.tool, resolved_args)

    board.complete(task, result)
    state["board"] = board.to_dict()
    state["board_last_completed_id"] = task.id
    return state


def board_replan(state: BoardAgentState) -> BoardAgentState:
    state["board_stuck_reason"] = state.get("board_stuck_reason") or ""
    board = IncidentBoard.from_dict(state["board"])
    last_id = state.get("board_last_completed_id") or ""
    if not last_id or last_id not in board._index:
        state["board_stuck_reason"] = "Replan missing last completed task id."
        return state

    last_task = board._index[last_id]
    llm = make_llm()
    reg = state["tool_registry"]
    llm_payload = board.build_llm_input(last_task)
    llm_payload["tool_list"] = _tool_list_lines(reg)

    prompt = (
        BOARD_REPLAN_SYSTEM.strip()
        + "\n\nTurn input (JSON):\n"
        + json.dumps(llm_payload, indent=2, default=str)
    )
    print("\n[board replan] Asking LLM for insight + new queue...")
    response = llm.invoke(prompt)
    raw = response.content if hasattr(response, "content") else str(response)

    try:
        parsed = parse_llm_response(raw, id_factory=lambda: str(uuid.uuid4())[:8])
    except ValueError as e:
        state["board_stuck_reason"] = f"Replan parse error: {e}"
        state["board"] = board.to_dict()
        return state

    for t in parsed.new_queue:
        t.criticality = _resolve_board_criticality(t.tool, t.args, t.criticality, reg)

    board.update_insight(last_id, parsed.insight, parsed.recall_hint)

    if not parsed.resolved and not parsed.new_queue:
        state["board_stuck_reason"] = "Planner returned an empty queue without resolved=true."
        state["board"] = board.to_dict()
        state["board_resolved"] = False
        return state

    board.enqueue(parsed.new_queue)
    state["board"] = board.to_dict()
    state["board_resolved"] = bool(parsed.resolved)
    state["board_step_count"] = int(state.get("board_step_count") or 0) + 1
    return state


def board_synthesize_report(state: BoardAgentState) -> BoardAgentState:
    llm = make_llm()
    board_dict = state["board"]
    history = board_dict.get("history") or []
    lines = []
    for h in history:
        lines.append(
            f"[{h.get('status')}] {h.get('id')} ({h.get('criticality')}): "
            f"{h.get('description', '')} — insight: {h.get('insight', '')}"
        )
    tasks_summary = "\n".join(lines) if lines else "(no completed tasks)"
    results = {h["id"]: h.get("result") for h in history if h.get("id")}
    results_text = json.dumps(results, indent=2, default=str)[:8000]
    prefix = ""
    if state.get("board_stuck_reason"):
        prefix += f"Note: {state['board_stuck_reason']}\n\n"
    if int(state.get("board_step_count") or 0) >= int(state.get("board_max_steps") or 0):
        prefix += f"Note: board_max_steps ({state.get('board_max_steps')}) reached.\n\n"

    prompt = prefix + REPORT_PROMPT.format(
        alert=json.dumps(state["alert"], indent=2),
        tasks_summary=tasks_summary,
        results=results_text,
    )
    print("\n[board reporter] Generating incident report...")
    response = llm.invoke(prompt)
    raw = response.content if hasattr(response, "content") else str(response)
    state["final_report"] = raw
    return state


def board_route_after_seed(state: BoardAgentState) -> str:
    if state.get("board_stuck_reason"):
        return "synthesize"
    if state.get("board_resolved"):
        return "synthesize"
    return "execute"


def board_route_after_replan(state: BoardAgentState) -> str:
    if state.get("board_stuck_reason"):
        return "synthesize"
    if state.get("board_resolved"):
        return "synthesize"
    if int(state.get("board_step_count") or 0) >= int(state.get("board_max_steps") or 999999):
        return "synthesize"
    q = state.get("board", {}).get("queue") or []
    if not q:
        state["board_stuck_reason"] = "Planner returned an empty queue without resolved=true."
        return "synthesize"
    return "execute"
