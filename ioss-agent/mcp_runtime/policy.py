from __future__ import annotations

from mcp_runtime.providers.kubernetes import build_kubernetes_policy, validate_kubernetes_call
from mcp_runtime.providers.loki import validate_loki_call
from mcp_runtime.providers.prometheus import validate_prometheus_call
from mcp_runtime.registry import RegistryEntry
from mcp_runtime.types import (
    KubernetesExecutionPolicy,
    ToolCallContext,
    ToolInvocation,
    ValidationResult,
)
from models import AnalysisContext


def build_kubernetes_execution_policy(context: AnalysisContext | None) -> KubernetesExecutionPolicy:
    if context is None:
        return KubernetesExecutionPolicy()

    namespace = (
        context.remediation_namespace
        or context.extracted_labels.get("k8s_namespace_name")
        or context.extracted_labels.get("namespace")
    )
    return build_kubernetes_policy(namespace, context.extracted_labels)


def validate_tool_call(
    ctx: ToolCallContext,
    invocation: ToolInvocation,
    entry: RegistryEntry,
) -> ValidationResult:
    normalized = dict(invocation.args)

    if entry.family == "loki":
        return validate_loki_call(normalized)
    if entry.family == "prometheus":
        return validate_prometheus_call(normalized)
    if entry.family == "kubernetes":
        return validate_kubernetes_call(ctx, invocation.tool_name, normalized, entry)
    return ValidationResult(True, normalized)
