from __future__ import annotations

from typing import TYPE_CHECKING, Any

from mcp_runtime.types import KubernetesExecutionPolicy, ToolCallContext, ValidationResult

if TYPE_CHECKING:
    from mcp_runtime.registry import RegistryEntry

KUBERNETES_ANALYSIS_TOOL_NAMES = frozenset(
    {
        "pods_list",
        "pods_list_in_namespace",
        "pods_get",
        "pods_log",
        "pods_top",
        "events_list",
        "namespaces_list",
        "nodes_top",
        "nodes_log",
        "nodes_stats_summary",
        "resources_get",
        "resources_list",
        "configuration_view",
    }
)

KUBERNETES_REMEDIATION_TOOL_NAMES = frozenset(
    {
        "pods_delete",
        "pods_exec",
        "pods_run",
        "resources_create_or_update",
        "resources_scale",
        "resources_delete",
    }
)

KUBERNETES_TOOL_NAMES = KUBERNETES_ANALYSIS_TOOL_NAMES | KUBERNETES_REMEDIATION_TOOL_NAMES

MUTATING_KUBERNETES_TOOL_NAMES = frozenset(KUBERNETES_REMEDIATION_TOOL_NAMES)

FORBIDDEN_RESOURCE_KINDS = frozenset(
    {
        "secret",
        "secrets",
        "serviceaccount",
        "serviceaccounts",
        "clusterrole",
        "clusterroles",
        "clusterrolebinding",
        "clusterrolebindings",
        "role",
        "roles",
        "rolebinding",
        "rolebindings",
        "networkpolicy",
        "networkpolicies",
    }
)


def build_kubernetes_policy(
    namespace: str | None, labels: dict[str, str]
) -> KubernetesExecutionPolicy:
    deployment_name = labels.get("k8s_deployment_name")
    pod_name = labels.get("k8s_pod_name")
    node_name = labels.get("k8s_node_name")

    return KubernetesExecutionPolicy(
        namespace=namespace,
        workload_kind="Deployment" if deployment_name else None,
        workload_name=deployment_name or pod_name,
        deployment_name=deployment_name,
        pod_names=frozenset({pod_name} if pod_name else ()),
        node_names=frozenset({node_name} if node_name else ()),
    )


def is_mutating_tool(tool_name: str) -> bool:
    return tool_name in MUTATING_KUBERNETES_TOOL_NAMES


def validate_kubernetes_call(
    ctx: ToolCallContext,
    tool_name: str,
    args: dict[str, Any],
    entry: RegistryEntry,
) -> ValidationResult:
    if ctx.phase == "remediation":
        return _validate_kubernetes_remediation_call(tool_name, args, entry, ctx.kubernetes_policy)
    return _validate_kubernetes_analysis_call(tool_name, args, entry, ctx.kubernetes_policy)


def _validate_kubernetes_analysis_call(
    tool_name: str,
    args: dict[str, Any],
    entry: RegistryEntry,
    policy: KubernetesExecutionPolicy,
) -> ValidationResult:
    normalized = dict(args)

    if entry.mutating:
        return ValidationResult(
            False,
            normalized,
            f"Mutating Kubernetes tool '{tool_name}' is blocked during analysis.",
        )

    namespace_result = _normalize_analysis_namespace(tool_name, normalized, policy)
    if not namespace_result.allowed:
        return namespace_result
    return ValidationResult(True, namespace_result.normalized_args)


def _validate_kubernetes_remediation_call(
    tool_name: str,
    args: dict[str, Any],
    _entry: RegistryEntry,
    policy: KubernetesExecutionPolicy,
) -> ValidationResult:
    normalized = dict(args)

    namespace_result = _normalize_remediation_namespace(tool_name, normalized, policy)
    if not namespace_result.allowed:
        return namespace_result
    normalized = namespace_result.normalized_args

    if tool_name.startswith("resources_"):
        kind = normalized.get("kind")
        if _is_forbidden_resource_kind(kind):
            return ValidationResult(
                False,
                normalized,
                f"Access to resource kind '{kind}' is forbidden by execution policy.",
            )
    return ValidationResult(True, normalized)


def _normalize_analysis_namespace(
    tool_name: str,
    args: dict[str, Any],
    policy: KubernetesExecutionPolicy,
) -> ValidationResult:
    normalized = dict(args)
    if not _tool_uses_namespace(tool_name):
        return ValidationResult(True, normalized)

    namespace = normalized.get("namespace")
    if namespace is not None:
        return ValidationResult(True, normalized)
    if not policy.namespace:
        return ValidationResult(True, normalized)
    normalized["namespace"] = policy.namespace
    return ValidationResult(True, normalized)


def _normalize_remediation_namespace(
    tool_name: str,
    args: dict[str, Any],
    policy: KubernetesExecutionPolicy,
) -> ValidationResult:
    normalized = dict(args)
    if not _tool_uses_namespace(tool_name):
        return ValidationResult(True, normalized)
    if not policy.namespace:
        return ValidationResult(
            False,
            normalized,
            "Kubernetes remediation requires an allowed namespace but none is available in context.",
        )

    namespace = normalized.get("namespace")
    if namespace is None:
        normalized["namespace"] = policy.namespace
        return ValidationResult(True, normalized)
    if str(namespace) != policy.namespace:
        return ValidationResult(
            False,
            normalized,
            f"Namespace '{namespace}' is outside allowed namespace '{policy.namespace}'.",
        )
    return ValidationResult(True, normalized)


def _tool_uses_namespace(tool_name: str) -> bool:
    return tool_name.startswith(
        (
            "pods_",
            "events_",
            "resources_",
        )
    )


def _is_forbidden_resource_kind(kind: Any) -> bool:
    return isinstance(kind, str) and kind.strip().lower() in FORBIDDEN_RESOURCE_KINDS
