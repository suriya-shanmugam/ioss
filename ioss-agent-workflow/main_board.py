"""
main_board.py — IncidentBoard agent entrypoint (queue + insight compression + recall).

Usage:
    export GEMINI_API_KEY=your_key_here
    python main_board.py
"""

import json
import sys

from graph_builder_board import build_board_graph
from models import BoardAgentState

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


def main():
    print("\n=== IncidentBoard agent (insight history + recall) ===\n")
    graph = build_board_graph()

    initial_state: BoardAgentState = {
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

    try:
        final_state = graph.invoke(initial_state)
    except KeyboardInterrupt:
        print("Agent interrupted.", file=sys.stderr)
        sys.exit(1)

    print(final_state.get("final_report", ""))
    print("\n--- Board queue (final) ---")
    print(json.dumps(final_state.get("board", {}).get("queue"), indent=2))
    print("--- History size ---", len(final_state.get("board", {}).get("history") or []))


if __name__ == "__main__":
    main()
