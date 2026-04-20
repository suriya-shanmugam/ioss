"""LangGraph nodes: remediation planner -> execute loop, then synthesize."""

from __future__ import annotations

from investigation import ExecutionLedger, new_unique_id, parse_planner_turn
from investigation.models import LedgerEntry
from investigation.prompts import build_planner_system
from llm_factory import make_llm
from state import AgentState

from graph_investigation.executor import execute_next_invocation
from graph_investigation.prompt_build import build_planner_user_message
from graph_investigation.reporting import build_final_report_prompt
from langfuse_tracing import build_langchain_callbacks, start_observation


def _llm_text(response: object) -> str:
    return str(response.content) if hasattr(response, "content") else str(response)


def _result_error_message(result: object) -> str | None:
    if not isinstance(result, dict):
        return None
    if result.get("blocked_by_policy"):
        return str(result.get("reason") or "Execution blocked by policy.")
    if result.get("error"):
        return str(result["error"])
    if result.get("isError"):
        return "Kubernetes MCP tool returned an error."
    return None


def run_planner(state: AgentState) -> AgentState:
    with start_observation(
        "ioss.remediation.run_planner",
        metadata={"remediation_step_count": int(state.get("remediation_step_count") or 0)},
    ):
        state["session_stuck_reason"] = state.get("session_stuck_reason") or ""
        ledger = ExecutionLedger.from_dict(state.get("execution_ledger"))

        system = build_planner_system(
            has_last_execution=state.get("last_execution") is not None,
            ledger_entry_count=len(ledger.entries),
        )
        user_msg = build_planner_user_message(state, ledger.summary_for_llm())
        prompt = system.strip() + "\n\nContext (JSON):\n" + user_msg

        print("\n[remediation planner] LLM turn...")
        invoke_config = {
            "callbacks": build_langchain_callbacks(),
            "run_name": "ioss.remediation.run_planner",
        }
        raw = _llm_text(make_llm("planner").invoke(prompt, config=invoke_config))

        try:
            parsed = parse_planner_turn(raw)
        except ValueError as e:
            state["session_stuck_reason"] = f"Planner parse error: {e}"
            state["execution_ledger"] = ledger.to_dict()
            return state

    if state.get("last_execution"):
        uid = state["last_execution"]["unique_id"]
        if parsed.insight_for_last_step:
            ledger.update_insight(uid, parsed.insight_for_last_step)
        else:
            ledger.update_insight(uid, "(planner returned no insight)")
            state["session_stuck_reason"] = state["session_stuck_reason"] or (
                "Planner omitted insight_for_last_step after execution."
            )
        state["last_execution"] = None

    if parsed.execution_complete:
        state["execution_complete"] = True
        state["next_action"] = None
        state["remediation_plan"] = []
    else:
        state["execution_complete"] = False
        state["next_action"] = parsed.next_action
        state["remediation_plan"] = [p.to_dict() for p in parsed.remediation_plan]
        if int(state.get("remediation_step_count") or 0) >= int(
            state.get("remediation_max_steps") or 999999
        ):
            state["session_stuck_reason"] = (
                state.get("session_stuck_reason") or "remediation_max_steps reached."
            )
        elif not state.get("next_action"):
            state["session_stuck_reason"] = state.get("session_stuck_reason") or (
                "No next_action while execution_complete is false."
            )

    state["execution_ledger"] = ledger.to_dict()
    return state


def execute_invocation(state: AgentState) -> AgentState:
    inv = state.get("next_action")
    if not inv or not isinstance(inv, dict):
        state["session_stuck_reason"] = (
            state.get("session_stuck_reason") or "execute_invocation with empty next_action."
        )
        return state

    tool = inv.get("tool")
    args = dict(inv.get("args") or {})
    if not tool or not isinstance(tool, str):
        state["session_stuck_reason"] = "next_action.tool missing or invalid."
        return state

    ledger = ExecutionLedger.from_dict(state.get("execution_ledger"))
    uid = new_unique_id()

    print(f"\n[remediation execute] {uid[:8]}… {tool}")

    with start_observation(
        "ioss.remediation.execute_invocation",
        metadata={"tool": tool, "unique_id": uid},
        input_payload={"tool": tool, "args": args},
    ):
        result, args_used = execute_next_invocation(
            unique_id=uid,
            tool=tool,
            args=args,
            registry=state["tool_registry"],
            ledger=ledger,
            state=state,
        )

    entry = LedgerEntry(unique_id=uid, tool=tool, args=args_used, result=result)
    ledger.append(entry)
    state["execution_ledger"] = ledger.to_dict()
    state["last_execution"] = {
        "unique_id": uid,
        "tool": tool,
        "args": args_used,
        "raw_result": result,
    }
    state["next_action"] = None
    state["remediation_step_count"] = int(state.get("remediation_step_count") or 0) + 1
    error_message = _result_error_message(result)
    if error_message:
        if isinstance(result, dict) and result.get("blocked_by_policy"):
            # Policy blocks are unrecoverable — terminate immediately.
            state["session_stuck_reason"] = state.get("session_stuck_reason") or error_message
        # For MCP tool errors (isError) or generic errors, do NOT set session_stuck_reason.
        # The planner will see the failure in last_execution.raw_result and can retry
        # with an alternative approach (e.g. rollout undo after a failed SSA patch).
    return state


def synthesize_report(state: AgentState) -> AgentState:
    with start_observation("ioss.remediation.synthesize_report"):
        print("\n[remediation reporter] Generating incident report...")
        prompt = build_final_report_prompt(state)
        invoke_config = {
            "callbacks": build_langchain_callbacks(),
            "run_name": "ioss.remediation.synthesize_report",
        }
        state["final_report"] = _llm_text(make_llm("reporter").invoke(prompt, config=invoke_config))
    return state


def route_after_planner(state: AgentState) -> str:
    """Do not mutate state here — LangGraph may not merge conditional-edge side effects."""
    if state.get("session_stuck_reason") or state.get("execution_complete"):
        return "synthesize"
    if not state.get("next_action"):
        return "synthesize"
    return "execute"
