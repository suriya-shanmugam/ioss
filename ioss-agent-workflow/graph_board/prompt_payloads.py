"""JSON payloads and full prompt strings for seed and replan LLM calls."""

from __future__ import annotations

import json

from incident_board import IncidentBoard
from incident_board.models import BoardTask
from incident_board.prompts import BOARD_INITIAL_SYSTEM, BOARD_REPLAN_SYSTEM

from .helpers import tool_registry_lines


def build_seed_prompt(alert: dict, platform_context: str, registry: dict) -> str:
    user_payload = {
        "tool_list": tool_registry_lines(registry),
        "incident_context": {
            "alert": alert,
            "platform_context": platform_context,
        },
    }
    return (
        BOARD_INITIAL_SYSTEM.strip()
        + "\n\nUser message (JSON):\n"
        + json.dumps(user_payload, indent=2)
    )


def build_replan_prompt(board: IncidentBoard, last_task: BoardTask, registry: dict) -> str:
    payload = board.build_llm_input(last_task)
    payload["tool_list"] = tool_registry_lines(registry)
    return (
        BOARD_REPLAN_SYSTEM.strip()
        + "\n\nTurn input (JSON):\n"
        + json.dumps(payload, indent=2, default=str)
    )
