"""
Shared fixtures for graph flow tests (mocked LLM / HITL / tools).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

# Repo root: .../ioss-agent-workflow
REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(autouse=True)
def no_mcp_discovery(monkeypatch: pytest.MonkeyPatch) -> None:
    """Avoid spawning MCP subprocesses during load_context."""
    from tools import TOOL_REGISTRY

    def _builtin_only(_root: Any = None) -> dict:
        return dict(TOOL_REGISTRY)

    monkeypatch.setattr("tools.build_effective_tool_registry", _builtin_only)
    monkeypatch.setattr("context_loader.build_effective_tool_registry", _builtin_only)


@pytest.fixture
def sample_alert() -> dict:
    return {
        "alertname": "TestAlert",
        "severity": "warning",
        "namespace": "app",
        "service": "api",
        "summary": "test",
        "description": "test incident",
        "labels": {},
        "fired_at": "2026-04-03T12:00:00Z",
    }


@pytest.fixture
def base_initial_state(sample_alert: dict) -> dict:
    from models import AgentState

    s: AgentState = {
        "alert": sample_alert,
        "config_context": "",
        "runbook_context": "",
        "platform_context": "",
        "tool_registry": {},
        "tasks": [],
        "current_task_index": 0,
        "results": {},
        "diagnostic_summary": "",
        "destructive_history": [],
        "replanning_notes": "",
        "final_report": "",
    }
    return s
