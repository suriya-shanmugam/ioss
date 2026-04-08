from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


@dataclass
class ExecutionPolicy:
    namespace: str | None
    workload_kind: str | None
    workload_name: str | None
    deployment_name: str | None
    pod_names: frozenset[str]
    node_names: frozenset[str]

    def to_prompt_dict(self) -> dict[str, Any]:
        return {
            "namespace": self.namespace,
            "workload_kind": self.workload_kind,
            "workload_name": self.workload_name,
            "deployment_name": self.deployment_name,
            "pod_names": sorted(self.pod_names),
            "node_names": sorted(self.node_names),
        }


def build_execution_policy(diagnosis_context: dict[str, Any]) -> ExecutionPolicy:
    scope = diagnosis_context.get("scope") or {}
    targets = diagnosis_context.get("candidate_targets") or {}
    return ExecutionPolicy(
        namespace=scope.get("namespace"),
        workload_kind=scope.get("workload_kind"),
        workload_name=scope.get("workload_name"),
        deployment_name=targets.get("deployment_name"),
        pod_names=frozenset(str(name) for name in (targets.get("pod_names") or []) if name),
        node_names=frozenset(str(name) for name in (targets.get("node_names") or []) if name),
    )


def execution_policy_from_state(state: dict[str, Any]) -> ExecutionPolicy:
    raw = state.get("execution_policy")
    if isinstance(raw, ExecutionPolicy):
        return raw
    if isinstance(raw, dict):
        return ExecutionPolicy(
            namespace=raw.get("namespace"),
            workload_kind=raw.get("workload_kind"),
            workload_name=raw.get("workload_name"),
            deployment_name=raw.get("deployment_name"),
            pod_names=frozenset(raw.get("pod_names") or []),
            node_names=frozenset(raw.get("node_names") or []),
        )
    return build_execution_policy(state.get("diagnosis_context") or {})


def parse_resource_value(value: Any) -> dict[str, Any] | None:
    if isinstance(value, dict):
        return dict(value)
    if not isinstance(value, str):
        return None
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass
    try:
        import yaml

        parsed = yaml.safe_load(value)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None
