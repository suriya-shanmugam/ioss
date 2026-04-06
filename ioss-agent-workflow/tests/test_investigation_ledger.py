"""ExecutionLedger behaviour and tool criticality defaults."""

from __future__ import annotations

import pytest

from investigation import ExecutionLedger
from investigation.models import LedgerEntry


def test_append_and_summary_omits_raw_results():
    ledger = ExecutionLedger()
    ledger.append(
        LedgerEntry(
            unique_id="abc",
            tool="restart_deployment",
            args={"namespace": "app", "deployment_name": "api"},
            result={"status": "success"},
        )
    )
    summ = ledger.summary_for_llm()
    assert len(summ) == 1
    assert summ[0]["unique_id"] == "abc"
    assert summ[0]["tool"] == "restart_deployment"
    assert "success" not in str(summ)


def test_update_insight():
    ledger = ExecutionLedger()
    ledger.append(
        LedgerEntry(unique_id="u1", tool="t", args={}, result={"x": 1}, insight="")
    )
    ledger.update_insight("u1", "Pods look unhealthy.")
    assert ledger.entries[0].insight == "Pods look unhealthy."


def test_update_insight_unknown_id_raises():
    ledger = ExecutionLedger()
    with pytest.raises(KeyError):
        ledger.update_insight("missing", "x")


def test_fetch_result():
    ledger = ExecutionLedger()
    ledger.append(LedgerEntry(unique_id="id1", tool="t", args={}, result={"k": "v"}))
    assert ledger.fetch_result("id1") == {"k": "v"}


def test_unknown_tool_criticality_defaults_safe():
    from tools import get_effective_criticality

    assert get_effective_criticality("no_such_tool", {}, {}) == "SAFE"


def test_roundtrip_dict():
    ledger = ExecutionLedger()
    ledger.append(LedgerEntry(unique_id="z", tool="z", args={"a": 1}, result={"ok": True}))
    d = ledger.to_dict()
    l2 = ExecutionLedger.from_dict(d)
    assert len(l2.entries) == 1
    assert l2.entries[0].unique_id == "z"
    assert l2.entries[0].result == {"ok": True}
