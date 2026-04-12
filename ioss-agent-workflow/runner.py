from __future__ import annotations

from typing import Any

from execution_policy import build_execution_policy
from graph_builder import build_graph
from langfuse_tracing import build_langchain_callbacks, start_observation
from state import AgentState


def _alert_from_diagnosis_context(diagnosis_context: dict[str, Any]) -> dict[str, Any]:
    scope = diagnosis_context.get("scope") or {}
    return {
        "alertname": scope.get("service") or scope.get("workload_name") or "DiagnosisContextAlert",
        "severity": "critical",
        "namespace": scope.get("namespace") or "default",
        "service": scope.get("service") or scope.get("workload_name") or "unknown",
        "summary": diagnosis_context.get("incident_summary") or "Kubernetes remediation requested",
        "description": (diagnosis_context.get("hypothesis") or {}).get(
            "statement", "Diagnosis context provided by process_analyze."
        ),
        "labels": {},
        "fired_at": "",
    }


def run_remediation_workflow(
    *,
    diagnosis_context: dict[str, Any],
    alert: dict[str, Any] | None = None,
    remediation_max_steps: int = 20,
) -> dict[str, Any]:
    with start_observation(
        "ioss.remediation.workflow",
        metadata={"namespace": (diagnosis_context.get("scope") or {}).get("namespace")},
        input_payload=diagnosis_context,
    ):
        graph = build_graph()
        execution_policy = build_execution_policy(diagnosis_context).to_prompt_dict()
        initial_state: AgentState = {
            "alert": alert or _alert_from_diagnosis_context(diagnosis_context),
            "diagnosis_context": diagnosis_context,
            "execution_policy": execution_policy,
            "config_context": "",
            "runbook_context": "",
            "platform_context": "",
            "tool_registry": {},
            "remediation_plan": [],
            "execution_ledger": {},
            "next_action": None,
            "execution_complete": False,
            "last_execution": None,
            "remediation_step_count": 0,
            "remediation_max_steps": remediation_max_steps,
            "session_stuck_reason": "",
            "final_report": "",
        }
        invoke_config = {
            "callbacks": build_langchain_callbacks(),
            "run_name": "ioss.remediation.workflow",
        }
        final_state = graph.invoke(initial_state, config=invoke_config)
    entries = (final_state.get("execution_ledger") or {}).get("entries") or []
    successful_entries = [
        entry
        for entry in entries
        if not (entry.get("result") or {}).get("blocked_by_policy")
        and not (entry.get("result") or {}).get("error")
        and not (entry.get("result") or {}).get("isError")
    ]
    return {
        "final_report": final_state.get("final_report") or "",
        "execution_ledger": final_state.get("execution_ledger") or {},
        "session_stuck_reason": final_state.get("session_stuck_reason") or "",
        "execution_complete": bool(final_state.get("execution_complete")),
        "executed_actions": [entry.get("tool") for entry in successful_entries],
        "action_count": len(successful_entries),
    }
