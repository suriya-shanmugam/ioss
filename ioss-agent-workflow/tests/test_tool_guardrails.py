from __future__ import annotations

from execution_policy import ExecutionPolicy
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
