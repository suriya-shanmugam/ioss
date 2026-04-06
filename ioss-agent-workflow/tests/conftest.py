"""Shared fixtures for graph flow tests (mocked LLM / MCP tools)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(autouse=True)
def no_mcp_discovery(monkeypatch: pytest.MonkeyPatch) -> None:
    """Avoid contacting the real MCP server during tests."""
    from models import ToolMeta

    registry = {
        "mcp:kubernetes:pods_delete": ToolMeta(
            name="mcp:kubernetes:pods_delete",
            description="Delete a pod",
            criticality="MEDIUM",
            params=["namespace", "name"],
        ),
        "mcp:kubernetes:resources_scale": ToolMeta(
            name="mcp:kubernetes:resources_scale",
            description="Scale a workload",
            criticality="HIGH",
            params=["apiVersion", "kind", "name", "namespace", "replicas"],
        ),
    }

    def _builtin_only(_root: Any = None) -> dict:
        return dict(registry)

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
def base_agent_state(sample_alert: dict) -> dict:
    from models import AgentState

    s: AgentState = {
        "alert": sample_alert,
        "diagnosis_context": {
            "schema_version": "1",
            "incident_summary": "api deployment is degraded",
            "scope": {
                "namespace": "app",
                "service": "api",
                "workload_kind": "Deployment",
                "workload_name": "api",
            },
            "hypothesis": {
                "category": "crash_loop",
                "statement": "api pods are crash looping",
                "confidence": "high",
            },
            "evidence": [{"source": "kubernetes", "summary": "replicas unavailable"}],
            "candidate_targets": {
                "deployment_name": "api",
                "pod_names": ["api-123"],
                "node_names": [],
            },
        },
        "execution_policy": {
            "namespace": "app",
            "workload_kind": "Deployment",
            "workload_name": "api",
            "deployment_name": "api",
            "pod_names": ["api-123"],
            "node_names": [],
        },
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
    return s
