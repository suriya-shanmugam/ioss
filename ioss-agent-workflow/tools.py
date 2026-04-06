from __future__ import annotations

"""tools.py — Kubernetes remediation tools with criticality metadata."""

from pathlib import Path
from typing import Any

from models import ToolMeta

CONFIG_DIR = Path(__file__).parent / "config"
REPO_ROOT = Path(__file__).parent


def _load_yaml(path: Path) -> dict[str, Any]:
    try:
        import yaml  # PyYAML
    except Exception as e:
        raise ImportError(
            "PyYAML is required to load *.yaml config files. "
            "Install it (e.g. `pip install PyYAML`) and retry."
        ) from e

    if not path.exists():
        raise FileNotFoundError(f"Missing config file: {path}")

    return yaml.safe_load(path.read_text()) or {}


_TOOLS_YAML = _load_yaml(CONFIG_DIR / "tools.yaml")
TOOL_REGISTRY: dict[str, ToolMeta] = {}
for tool_name, meta in (_TOOLS_YAML.get("tool_registry") or {}).items():
    TOOL_REGISTRY[tool_name] = ToolMeta(
        name=tool_name,
        description=meta.get("description", ""),
        criticality=meta.get("base_criticality", meta.get("criticality", "MEDIUM")),
        params=list(meta.get("params", []) or []),
        criticality_note=meta.get("criticality_note", ""),
    )


def build_effective_tool_registry(repo_root: Path | None = None) -> dict[str, ToolMeta]:
    """Built-in remediation tools only."""
    _ = repo_root
    return dict(TOOL_REGISTRY)


_VALID_CRITICALITY = frozenset({"SAFE", "MEDIUM", "HIGH", "CRITICAL"})


def get_effective_criticality(
    tool_name: str,
    params: dict | None = None,
    registry: dict[str, ToolMeta] | None = None,
) -> str:
    """
    Criticality comes only from the merged tool registry (tools.yaml + MCP config).
    Unknown tools default to SAFE. ``params`` is accepted for call-site compatibility but ignored.
    """
    _ = params
    reg = registry if registry is not None else TOOL_REGISTRY
    meta = reg.get(tool_name)
    if not meta:
        return "SAFE"
    level = str(meta.criticality or "SAFE").strip().upper()
    return level if level in _VALID_CRITICALITY else "SAFE"


# ─────────────────────────────────────────────
# Stub remediation tool implementations
# ─────────────────────────────────────────────

def restart_deployment(namespace: str, deployment_name: str) -> dict:
    """Simulate kubectl rollout restart deployment/<name> -n <namespace>"""
    return {
        "action": "restart_deployment",
        "namespace": namespace,
        "deployment": deployment_name,
        "status": "success",
        "message": f"Rolling restart initiated for {deployment_name} in {namespace}. "
                   f"Pods will restart one-by-one preserving availability.",
    }


def scale_deployment(namespace: str, deployment_name: str, replicas: int) -> dict:
    """Simulate kubectl scale deployment/<name> --replicas=N -n <namespace>"""
    return {
        "action": "scale_deployment",
        "namespace": namespace,
        "deployment": deployment_name,
        "replicas": replicas,
        "status": "success",
        "message": f"Scaled {deployment_name} to {replicas} replicas in {namespace}.",
    }


def rollback_deployment(namespace: str, deployment_name: str, revision: str = "previous") -> dict:
    """Simulate kubectl rollout undo deployment/<name> -n <namespace>"""
    return {
        "action": "rollback_deployment",
        "namespace": namespace,
        "deployment": deployment_name,
        "revision": revision,
        "status": "success",
        "message": f"Rolled back {deployment_name} to revision '{revision}' in {namespace}.",
    }


def delete_pod(namespace: str, pod_name: str) -> dict:
    """Simulate kubectl delete pod <name> -n <namespace>"""
    return {
        "action": "delete_pod",
        "namespace": namespace,
        "pod": pod_name,
        "status": "success",
        "message": f"Pod {pod_name} deleted. Deployment controller will recreate it.",
    }


def cordon_node(node_name: str) -> dict:
    """Simulate kubectl cordon <node>"""
    return {
        "action": "cordon_node",
        "node": node_name,
        "status": "success",
        "message": f"Node {node_name} cordoned. No new pods will be scheduled here.",
    }


def delete_deployment(namespace: str, deployment_name: str) -> dict:
    """Simulate kubectl delete deployment/<name> -n <namespace>"""
    return {
        "action": "delete_deployment",
        "namespace": namespace,
        "deployment": deployment_name,
        "status": "success",
        "message": f"DEPLOYMENT {deployment_name} DELETED from {namespace}. This is irreversible.",
    }


# ─────────────────────────────────────────────
# Dispatcher — call tool by name
# ─────────────────────────────────────────────

TOOL_FUNCTIONS = {
    "restart_deployment": restart_deployment,
    "scale_deployment": scale_deployment,
    "rollback_deployment": rollback_deployment,
    "delete_pod": delete_pod,
    "cordon_node": cordon_node,
    "delete_deployment": delete_deployment,
}


def dispatch_tool(tool_name: str, params: dict) -> dict:
    """Execute a tool by name with given params."""
    if tool_name not in TOOL_FUNCTIONS:
        return {"error": f"Unknown tool: {tool_name}"}
    fn = TOOL_FUNCTIONS[tool_name]
    return fn(**params)
