"""LangGraph node callables and conditional edge functions for the IncidentBoard graph."""

from __future__ import annotations

import uuid

from incident_board import IncidentBoard, parse_llm_response
from llm_factory import make_llm
from models import AgentState

from .criticality import apply_criticality_to_tasks, criticality_for_board_task
from .helpers import incident_context_from_alert, text_from_llm_response
from .prompt_payloads import build_replan_prompt, build_seed_prompt
from .reporting import build_final_report_prompt
from .task_execution import (
    hitl_outcome_modifies_or_blocks,
    task_needs_hitl,
    tool_result_for_task,
)


def _short_id_factory():
    return str(uuid.uuid4())[:8]


def board_seed_plan(state: AgentState) -> AgentState:
    state["board_stuck_reason"] = ""
    board = IncidentBoard(incident_context_from_alert(state["alert"]))
    reg = state["tool_registry"]

    print("\n[board seed] Asking LLM for initial queue...")
    prompt = build_seed_prompt(state["alert"], state["platform_context"], reg)
    raw = text_from_llm_response(make_llm().invoke(prompt))

    try:
        parsed = parse_llm_response(raw, id_factory=_short_id_factory)
    except ValueError as e:
        state["board_stuck_reason"] = f"Initial plan parse error: {e}"
        state["board"] = board.to_dict()
        return state

    apply_criticality_to_tasks(parsed.new_queue, reg)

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


def board_execute_step(state: AgentState) -> AgentState:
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

    task.criticality = criticality_for_board_task(task.tool, reg)

    if task_needs_hitl(task) and hitl_outcome_modifies_or_blocks(board, task, reg):
        state["board"] = board.to_dict()
        state["board_last_completed_id"] = task.id
        return state

    result = tool_result_for_task(board, task)
    board.complete(task, result)
    state["board"] = board.to_dict()
    state["board_last_completed_id"] = task.id
    return state


def board_replan(state: AgentState) -> AgentState:
    state["board_stuck_reason"] = state.get("board_stuck_reason") or ""
    board = IncidentBoard.from_dict(state["board"])
    last_id = state.get("board_last_completed_id") or ""

    if not last_id or last_id not in board._index:
        state["board_stuck_reason"] = "Replan missing last completed task id."
        return state

    last_task = board._index[last_id]
    reg = state["tool_registry"]

    print("\n[board replan] Asking LLM for insight + new queue...")
    prompt = build_replan_prompt(board, last_task, reg)
    raw = text_from_llm_response(make_llm().invoke(prompt))

    try:
        parsed = parse_llm_response(raw, id_factory=_short_id_factory)
    except ValueError as e:
        state["board_stuck_reason"] = f"Replan parse error: {e}"
        state["board"] = board.to_dict()
        return state

    apply_criticality_to_tasks(parsed.new_queue, reg)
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


def board_synthesize_report(state: AgentState) -> AgentState:
    print("\n[board reporter] Generating incident report...")
    prompt = build_final_report_prompt(state)
    state["final_report"] = text_from_llm_response(make_llm().invoke(prompt))
    return state


def board_route_after_seed(state: AgentState) -> str:
    if state.get("board_stuck_reason"):
        return "synthesize"
    if state.get("board_resolved"):
        return "synthesize"
    return "execute"


def board_route_after_replan(state: AgentState) -> str:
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
