from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Phase = Literal["analysis", "remediation"]


@dataclass(frozen=True)
class KubernetesExecutionPolicy:
    namespace: str | None = None
    workload_kind: str | None = None
    workload_name: str | None = None
    deployment_name: str | None = None
    pod_names: frozenset[str] = frozenset()
    node_names: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ToolCallContext:
    agent_name: str
    phase: Phase
    kubernetes_policy: KubernetesExecutionPolicy = field(default_factory=KubernetesExecutionPolicy)


@dataclass(frozen=True)
class ToolInvocation:
    tool_name: str
    args: dict[str, Any]


@dataclass(frozen=True)
class ValidationResult:
    allowed: bool
    normalized_args: dict[str, Any]
    reason: str = ""
    correctable: bool = False


@dataclass(frozen=True)
class ToolResult:
    raw: Any
    shaped: Any
    metadata: dict[str, Any] = field(default_factory=dict)
