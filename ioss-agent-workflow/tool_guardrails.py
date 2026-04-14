from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from execution_policy import ExecutionPolicy, parse_resource_value

# Resource kinds the remediation agent must never access.
# These are either security-sensitive or entirely outside the scope of workload remediation.
_FORBIDDEN_RESOURCE_KINDS: frozenset[str] = frozenset(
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


def _is_forbidden_kind(kind: Any) -> bool:
    return isinstance(kind, str) and kind.strip().lower() in _FORBIDDEN_RESOURCE_KINDS


@dataclass
class ValidationResult:
    allowed: bool
    normalized_params: dict[str, Any]
    reason: str = ""
    # If True, the rejection is a correctable usage error (e.g. wrong argument type).
    # The caller should surface it as a retryable tool error, NOT as a session-terminating
    # policy block. Only security-sensitive rejections should leave this False.
    correctable: bool = False


def _normalize_namespace(params: dict[str, Any], policy: ExecutionPolicy) -> ValidationResult:
    if not policy.namespace:
        return ValidationResult(False, dict(params), "Diagnosis context is missing scope.namespace.")
    namespace = params.get("namespace")
    if namespace is None:
        normalized = dict(params)
        normalized["namespace"] = policy.namespace
        return ValidationResult(True, normalized)
    if str(namespace) != policy.namespace:
        return ValidationResult(
            False,
            dict(params),
            f"Namespace '{namespace}' is outside allowed namespace '{policy.namespace}'.",
        )
    return ValidationResult(True, dict(params))


def _validate_name(name: Any, allowed: frozenset[str], label: str) -> str | None:
    if name is None:
        return f"{label} name is required by execution policy."
    if not allowed:
        return f"No allowed {label} targets were provided in diagnosis_context."
    value = str(name)
    if value not in allowed:
        return f"{label.capitalize()} '{value}' is outside allowed targets {sorted(allowed)}."
    return None


def _extract_name_from_label_selector(label_selector: Any) -> str | None:
    """Extract the first value from a label selector string, e.g. 'app=foo,env=prod' → 'foo'."""
    if not isinstance(label_selector, str):
        return None
    for part in label_selector.split(","):
        part = part.strip()
        for sep in ("=", "=="):
            if sep in part:
                _, _, value = part.partition(sep)
                return value.strip() or None
    return None


def _validate_workload_identity(name: Any, kind: Any, policy: ExecutionPolicy) -> str | None:
    expected_name = policy.deployment_name or policy.workload_name
    if expected_name and str(name or "") != expected_name:
        return f"Workload '{name}' does not match allowed workload '{expected_name}'."
    if policy.workload_kind and kind and str(kind) != policy.workload_kind:
        return f"Kind '{kind}' does not match allowed workload kind '{policy.workload_kind}'."
    return None


def _validate_resource_payload(resource: dict[str, Any], policy: ExecutionPolicy) -> str | None:
    metadata = dict(resource.get("metadata") or {})
    namespace = metadata.get("namespace")
    if policy.namespace and namespace and str(namespace) != policy.namespace:
        return f"Resource namespace '{namespace}' is outside allowed namespace '{policy.namespace}'."
    if policy.namespace and not namespace:
        metadata["namespace"] = policy.namespace
        resource["metadata"] = metadata

    kind = resource.get("kind")
    name = metadata.get("name")
    if kind in {"Deployment", "StatefulSet", "DaemonSet", "ReplicaSet", "Job", "Pod"}:
        workload_error = _validate_workload_identity(name, kind, policy)
        if workload_error:
            return workload_error
    return None


def validate_kubernetes_tool_call(
    tool_name: str,
    params: dict[str, Any],
    policy: ExecutionPolicy,
) -> ValidationResult:
    normalized = dict(params)

    if tool_name.startswith("mcp:kubernetes:pods_"):
        namespace_result = _normalize_namespace(normalized, policy)
        if not namespace_result.allowed:
            return namespace_result
        normalized = namespace_result.normalized_params
        if tool_name in {"mcp:kubernetes:pods_delete", "mcp:kubernetes:pods_get", "mcp:kubernetes:pods_log"}:
            error = _validate_name(normalized.get("name"), policy.pod_names, "pod")
            if error:
                return ValidationResult(False, normalized, error)
        if tool_name == "mcp:kubernetes:pods_exec":
            command = normalized.get("command")
            if isinstance(command, str):
                return ValidationResult(
                    False,
                    normalized,
                    "pods_exec 'command' must be a list of strings, not a bare string. "
                    "Example: [\"kubectl\", \"rollout\", \"undo\", \"deployment/foo\", \"-n\", \"bar\"]",
                    correctable=True,
                )
        return ValidationResult(True, normalized)

    if tool_name.startswith("mcp:kubernetes:nodes_"):
        error = _validate_name(normalized.get("name"), policy.node_names, "node")
        if error:
            return ValidationResult(False, normalized, error)
        return ValidationResult(True, normalized)

    if tool_name.startswith("mcp:kubernetes:events_"):
        return _normalize_namespace(normalized, policy)

    if tool_name.startswith("mcp:kubernetes:resources_"):
        if _is_forbidden_kind(normalized.get("kind")):
            return ValidationResult(
                False,
                normalized,
                f"Access to resource kind '{normalized['kind']}' is forbidden by remediation policy. "
                "The remediation agent is scoped to workload resources only (Deployment, Pod, ReplicaSet, PVC, HPA).",
            )

        if "namespace" in normalized or tool_name != "mcp:kubernetes:resources_create_or_update":
            namespace_result = _normalize_namespace(normalized, policy)
            if not namespace_result.allowed:
                return namespace_result
            normalized = namespace_result.normalized_params

        if "resource" in normalized:
            resource = parse_resource_value(normalized.get("resource"))
            if resource is None:
                return ValidationResult(
                    False,
                    normalized,
                    "resources_create_or_update requires a JSON or YAML object resource payload.",
                )
            error = _validate_resource_payload(resource, policy)
            if error:
                return ValidationResult(False, normalized, error)
            normalized["resource"] = resource
            return ValidationResult(True, normalized)

        # Workload identity check applies only to mutating operations.
        # Read-only tools (resources_list, resources_get) must be allowed to inspect
        # adjacent resource kinds (e.g. ReplicaSet, PVC) needed for remediation decisions.

        _MUTATING_RESOURCE_TOOLS = {
            "mcp:kubernetes:resources_create_or_update",
            "mcp:kubernetes:resources_scale",
            "mcp:kubernetes:resources_delete",
        }
        if tool_name in _MUTATING_RESOURCE_TOOLS:
            effective_name = normalized.get("name") or _extract_name_from_label_selector(
                normalized.get("labelSelector")
            )
            workload_error = _validate_workload_identity(
                effective_name,
                normalized.get("kind"),
                policy,
            )
            if workload_error:
                return ValidationResult(False, normalized, workload_error)
        return ValidationResult(True, normalized)

    return ValidationResult(
        False,
        normalized,
        f"Tool '{tool_name}' is not permitted by the execute-stage Kubernetes guardrails.",
    )
