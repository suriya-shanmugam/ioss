"""
main.py — Entry point. Simulates receiving a Grafana alert and runs the DevOps agent
(IncidentBoard: queue + insight history + recall).

Usage:
    export GEMINI_API_KEY=your_key_here
    python main.py

    # or pipe auto-approvals for testing:
    echo -e "a\na\na" | python main.py
"""

import json
import sys

from graph_builder import build_graph
from models import AgentState

# ─────────────────────────────────────────────
# Simulated Grafana alert payload
# (in production this arrives via webhook)
# ─────────────────────────────────────────────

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


# ─────────────────────────────────────────────
# Colours
# ─────────────────────────────────────────────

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
    print(f"{BOLD}   IncidentBoard + Human-in-the-Loop (HITL){RESET}")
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


def _history_icon(status: str) -> str:
    return {"done": "✓", "failed": "✗", "skipped": "○"}.get(status, "?")


def print_board_audit(board: dict):
    print(f"{BOLD}Execution history (IncidentBoard):{RESET}")
    for h in board.get("history") or []:
        st = str(h.get("status", "")).lower()
        colour = GREEN if st == "done" else RED if st == "failed" else DIM
        crit = h.get("criticality", "")
        print(
            f"  {colour}{_history_icon(st)} [{crit:8}] {h.get('id')}: {h.get('tool')} "
            f"→ {st.upper()}{RESET}"
        )
        if h.get("insight"):
            print(f"      {DIM}insight: {h['insight'][:120]}{'…' if len(str(h.get('insight', ''))) > 120 else ''}{RESET}")


# ─────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────


def main():
    print_banner()
    print_alert(SAMPLE_ALERT)

    print(f"\n{DIM}Building LangGraph agent (IncidentBoard)...{RESET}")
    graph = build_graph()

    initial_state: AgentState = {
        "alert": SAMPLE_ALERT,
        "config_context": "",
        "runbook_context": "",
        "platform_context": "",
        "tool_registry": {},
        "board": {},
        "board_last_completed_id": "",
        "board_resolved": False,
        "board_step_count": 0,
        "board_max_steps": 40,
        "board_stuck_reason": "",
        "final_report": "",
    }

    print(f"\n{CYAN}{BOLD}Starting agent...{RESET}\n")

    try:
        final_state = graph.invoke(initial_state)
    except KeyboardInterrupt:
        print(f"\n{RED}Agent interrupted by user.{RESET}")
        sys.exit(1)

    print_report(final_state["final_report"])
    print_board_audit(final_state.get("board") or {})
    if final_state.get("board_stuck_reason"):
        print(f"{RED}Stuck: {final_state['board_stuck_reason']}{RESET}")
    print(f"\n{DIM}Final queue: {json.dumps((final_state.get('board') or {}).get('queue'), indent=2)}{RESET}\n")


if __name__ == "__main__":
    main()
