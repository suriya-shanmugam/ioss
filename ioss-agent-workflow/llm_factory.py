from __future__ import annotations

import sys
from pathlib import Path

_WORKFLOW_ROOT = Path(__file__).resolve().parent
_AGENT_ROOT = _WORKFLOW_ROOT.parent / "ioss-agent"

if str(_AGENT_ROOT) not in sys.path:
    sys.path.append(str(_AGENT_ROOT))

from agent_factory import AgentFactory

_ROLE_BY_PURPOSE = {
    "planner": "remediation_planner",
    "reporter": "remediation_reporter",
}


def _resolve_role(purpose: str) -> str:
    role = _ROLE_BY_PURPOSE.get(purpose)
    if role is None:
        raise ValueError(f"Unsupported remediation LLM purpose: {purpose}")
    return role


def make_llm(purpose: str = "planner"):
    factory = AgentFactory()
    role = _resolve_role(purpose)
    return factory.create_role_llm(role)
