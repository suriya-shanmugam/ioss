"""
main.py — Entry point. Simulates a diagnosis handoff and runs the remediation agent
(remediation plan + execution ledger + next action).

Usage:
    export GEMINI_API_KEY=your_key_here
    python main.py

"""

import json
import sys

from execution_policy import build_execution_policy
from graph_builder import build_graph
from models import AgentState

SAMPLE_ALERT = {
    "alertname": "PaymentsAPIHighErrorRate",
    "severity": "critical",
    "namespace": "app",
    "service": "api",
    "summary": "api error rate above threshold",
    "description": (
        "Elevated HTTP 5xx from the api deployment. "
        "One pod may be in CrashLoopBackOff."
    ),
    "labels": {
        "team": "platform",
        "environment": "production",
    },
    "fired_at": "2025-04-02T10:43:00Z",
}

SAMPLE_DIAGNOSIS_CONTEXT = {
    "schema_version": "1",
    "incident_summary": "api deployment is degraded because one pod is crash looping",
    "scope": {
        "cluster": "dev",
        "namespace": "app",
        "service": "api",
        "workload_kind": "Deployment",
        "workload_name": "api",
    },
    "hypothesis": {
        "category": "crash_loop",
        "statement": "One api pod is crash looping and reducing available capacity.",
        "confidence": "high",
    },
    "evidence": [
        {"source": "kubernetes", "summary": "deployment has unavailable replicas"},
    ],
    "candidate_targets": {
        "deployment_name": "api",
        "pod_names": ["api-7d4b9c-bad1"],
        "node_names": [],
    },
}

BOLD = "\033[1m"
RED = "\033[91m"
GREEN = "\033[92m"
CYAN = "\033[96m"
DIM = "\033[2m"
RESET = "\033[0m"


def print_banner():
    print()
    print(f"{BOLD}{'═' * 70}{RESET}")
    print(f"{BOLD}   DevOps Agent — Kubernetes Incident Resolver{RESET}")
    print(f"{BOLD}   Remediation session via Kubernetes MCP{RESET}")
    print(f"{BOLD}{'═' * 70}{RESET}")


def print_alert(alert: dict):
    print(f"\n{RED}{BOLD}🚨 INCOMING ALERT{RESET}")
    print(f"   Name      : {alert['alertname']}")
    print(f"   Severity  : {alert['severity'].upper()}")
    print(f"   Namespace : {alert['namespace']}")
    print(f"   Service   : {alert['service']}")
    print(f"   Summary   : {alert['summary']}")
    print(f"   Fired at  : {alert['fired_at']}")


def print_report(report: str):
    print(f"\n{BOLD}{'═' * 70}{RESET}")
    print(f"{BOLD}  INCIDENT REPORT{RESET}")
    print(f"{BOLD}{'═' * 70}{RESET}")
    print(report)
    print(f"{BOLD}{'═' * 70}{RESET}\n")


def print_ledger_audit(ledger: dict):
    print(f"{BOLD}Execution ledger:{RESET}")
    for e in ledger.get("entries") or []:
        uid = e.get("unique_id", "")[:8]
        print(f"  {GREEN}•{RESET} {uid}… {e.get('tool')} — {DIM}{str(e.get('insight', ''))[:100]}{RESET}")


def main():
    print_banner()
    print_alert(SAMPLE_ALERT)

    print(f"\n{DIM}Building remediation agent…{RESET}")
    graph = build_graph()
    execution_policy = build_execution_policy(SAMPLE_DIAGNOSIS_CONTEXT).to_prompt_dict()

    initial_state: AgentState = {
        "alert": SAMPLE_ALERT,
        "diagnosis_context": SAMPLE_DIAGNOSIS_CONTEXT,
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
        "remediation_max_steps": 40,
        "session_stuck_reason": "",
        "final_report": "",
    }

    print(f"\n{CYAN}{BOLD}Starting agent...{RESET}\n")

    try:
        final_state = graph.invoke(initial_state)
    except KeyboardInterrupt:
        print(f"\n{RED}Agent interrupted by user.{RESET}")
        sys.exit(1)

    print_report(final_state["final_report"])
    print_ledger_audit(final_state.get("execution_ledger") or {})
    if final_state.get("session_stuck_reason"):
        print(f"{RED}Session note: {final_state['session_stuck_reason']}{RESET}")
    print(f"\n{DIM}Remediation plan (final):{RESET}")
    print(json.dumps(final_state.get("remediation_plan") or [], indent=2))


if __name__ == "__main__":
    main()
