from __future__ import annotations

from execution_policy import ExecutionPolicy
from graph_investigation.executor import execute_next_invocation
from investigation import ExecutionLedger
from investigation.models import LedgerEntry
from tool_guardrails import validate_kubernetes_tool_call


def _policy() -> ExecutionPolicy:
    return ExecutionPolicy(
        namespace="app",
        workload_kind="Deployment",
        workload_name="api",
        deployment_name="api",
        pod_names=frozenset({"api-123"}),
        node_names=frozenset({"node-a"}),
    )


def test_pods_delete_with_allowed_target():
    result = validate_kubernetes_tool_call(
        "mcp:kubernetes:pods_delete",
        {"name": "api-123"},
        _policy(),
    )
    assert result.allowed is True
    assert result.normalized_params["namespace"] == "app"


def test_pods_delete_wrong_namespace_blocked():
    result = validate_kubernetes_tool_call(
        "mcp:kubernetes:pods_delete",
        {"namespace": "other", "name": "api-123"},
        _policy(),
    )
    assert result.allowed is False
    assert "outside allowed namespace" in result.reason


def test_pods_delete_wrong_pod_blocked():
    result = validate_kubernetes_tool_call(
        "mcp:kubernetes:pods_delete",
        {"namespace": "app", "name": "api-999"},
        _policy(),
    )
    assert result.allowed is False
    assert "outside allowed targets" in result.reason


def test_resources_scale_wrong_workload_blocked():
    result = validate_kubernetes_tool_call(
        "mcp:kubernetes:resources_scale",
        {
            "namespace": "app",
            "apiVersion": "apps/v1",
            "kind": "Deployment",
            "name": "payments",
            "replicas": 1,
        },
        _policy(),
    )
    assert result.allowed is False
    assert "does not match allowed workload" in result.reason


def test_resources_create_or_update_rewrites_missing_namespace():
    result = validate_kubernetes_tool_call(
        "mcp:kubernetes:resources_create_or_update",
        {
            "resource": {
                "apiVersion": "apps/v1",
                "kind": "Deployment",
                "metadata": {"name": "api"},
                "spec": {"replicas": 2},
            }
        },
        _policy(),
    )
    assert result.allowed is True
    resource = result.normalized_params["resource"]
    assert resource["metadata"]["namespace"] == "app"


def test_cluster_scoped_tool_blocked():
    result = validate_kubernetes_tool_call(
        "mcp:kubernetes:namespaces_list",
        {},
        _policy(),
    )
    assert result.allowed is False
    assert "not permitted" in result.reason


def test_pods_exec_command_as_list_allowed():
    result = validate_kubernetes_tool_call(
        "mcp:kubernetes:pods_exec",
        {
            "namespace": "app",
            "name": "api-123",
            "command": ["kubectl", "rollout", "undo", "deployment/api", "-n", "app"],
        },
        _policy(),
    )
    assert result.allowed is True


def test_pods_exec_command_as_string_blocked():
    result = validate_kubernetes_tool_call(
        "mcp:kubernetes:pods_exec",
        {
            "namespace": "app",
            "name": "api-123",
            "command": "kubectl rollout undo deployment/api -n app",
        },
        _policy(),
    )
    assert result.allowed is False
    assert result.correctable is True
    assert "must be a list" in result.reason


def _state_with_policy() -> dict:
    return {
        "execution_policy": _policy(),
        "diagnosis_context": {
            "scope": {"namespace": "app"},
            "candidate_targets": {"deployment_name": "api", "pod_names": []},
        },
    }


def test_pods_exec_before_ssa_returns_recoverable_error():
    """pods_exec must be blocked (recoverable) if no resources_create_or_update in ledger."""
    ledger = ExecutionLedger()
    result, _ = execute_next_invocation(
        unique_id="u1",
        tool="mcp:kubernetes:pods_exec",
        args={"namespace": "app", "name": "api-123", "command": ["kubectl", "version"]},
        registry={},
        ledger=ledger,
        state=_state_with_policy(),
    )
    assert result.get("isError") is True
    assert "resources_create_or_update" in result["error"]
    assert result.get("blocked_by_policy") is None


def test_pods_exec_after_ssa_is_not_pre_blocked():
    """pods_exec ordering check passes once a patch has been attempted."""
    ledger = ExecutionLedger()
    ledger.append(
        LedgerEntry(
            unique_id="p1",
            tool="mcp:kubernetes:resources_create_or_update",
            args={},
            result={"ok": True},
        )
    )
    # The call will fail at dispatch (no real MCP), but it must NOT be blocked
    # by the ordering check — the isError/blocked_by_policy must not come from it.
    result, _ = execute_next_invocation(
        unique_id="u2",
        tool="mcp:kubernetes:pods_exec",
        args={"namespace": "app", "name": "api-123", "command": ["kubectl", "version"]},
        registry={},
        ledger=ledger,
        state=_state_with_policy(),
    )
    # Should not be the ordering-enforcement error
    assert "resources_create_or_update" not in str(result.get("error", ""))


def _pvc_full_state() -> dict:
    return {
        "execution_policy": _policy(),
        "diagnosis_context": {
            "incident_summary": "PVCFull: the cartservice PVC is at 100% capacity due to a pvc-filler sidecar",
            "scope": {"namespace": "app"},
            "candidate_targets": {"deployment_name": "api", "pod_names": ["api-123"]},
            "hypothesis": {
                "category": "pvc_full",
                "statement": "A pvc-filler container filled the volume; disk full.",
            },
        },
    }


def test_pods_exec_before_ssa_allowed_for_pvc_full():
    """PVCFull runbook requires pods_exec before any SSA patch; guard must not block it."""
    ledger = ExecutionLedger()
    result, _ = execute_next_invocation(
        unique_id="u3",
        tool="mcp:kubernetes:pods_exec",
        args={
            "namespace": "app",
            "name": "api-123",
            "container": "pvc-filler",
            "command": ["rm", "-f", "/data/.pvc-fill.dat"],
        },
        registry={},
        ledger=ledger,
        state=_pvc_full_state(),
    )
    # Must NOT be the SSA-ordering enforcement error
    assert "resources_create_or_update" not in str(result.get("error", ""))


def test_pods_exec_before_ssa_still_blocked_for_non_pvc():
    """SSA-first guard still fires for non-PVCFull scenarios (regression guard)."""
    ledger = ExecutionLedger()
    result, _ = execute_next_invocation(
        unique_id="u4",
        tool="mcp:kubernetes:pods_exec",
        args={"namespace": "app", "name": "api-123", "command": ["kubectl", "version"]},
        registry={},
        ledger=ledger,
        state=_state_with_policy(),
    )
    assert result.get("isError") is True
    assert "resources_create_or_update" in result["error"]
