from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

WORKFLOW_ROOT = Path(__file__).resolve().parents[2] / "ioss-agent-workflow"


def _clear_llm_factory_modules() -> None:
    for name in ("llm_factory",):
        sys.modules.pop(name, None)


@pytest.fixture
def llm_factory_module(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.syspath_prepend(str(WORKFLOW_ROOT))
    _clear_llm_factory_modules()
    return importlib.import_module("llm_factory")


def test_make_llm_planner_uses_explicit_remediation_planner_role(
    llm_factory_module,
    monkeypatch: pytest.MonkeyPatch,
):
    calls: list[tuple[str, str]] = []

    class FakeFactory:
        def create_role_llm(self, role: str):
            calls.append(("create_role_llm", role))
            return f"llm:{role}"

    monkeypatch.setattr(llm_factory_module, "AgentFactory", FakeFactory)

    llm = llm_factory_module.make_llm("planner")

    assert llm == "llm:remediation_planner"
    assert calls == [("create_role_llm", "remediation_planner")]


def test_make_llm_reporter_uses_explicit_remediation_reporter_role(
    llm_factory_module,
    monkeypatch: pytest.MonkeyPatch,
):
    calls: list[tuple[str, str]] = []

    class FakeFactory:
        def create_role_llm(self, role: str):
            calls.append(("create_role_llm", role))
            return f"llm:{role}"

    monkeypatch.setattr(llm_factory_module, "AgentFactory", FakeFactory)

    llm = llm_factory_module.make_llm("reporter")

    assert llm == "llm:remediation_reporter"
    assert calls == [("create_role_llm", "remediation_reporter")]
