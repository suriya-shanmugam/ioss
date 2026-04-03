from __future__ import annotations

"""
tools.py — Stub DevOps tools with criticality metadata.

Each tool is a plain function that simulates a real K8s / observability call.
In production these would call the Kubernetes MCP server and Grafana APIs.

Criticality levels: SAFE | MEDIUM | HIGH | CRITICAL
"""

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


_CRITICALITY_YAML = _load_yaml(CONFIG_DIR / "criticality.yaml").get("criticality", {})


def build_effective_tool_registry(repo_root: Path | None = None) -> dict[str, ToolMeta]:
    """Built-in tools from tools.yaml plus MCP tools discovered from config/mcp.yaml."""
    from mcp_bridge import discover_mcp_tools

    root = repo_root or REPO_ROOT
    merged: dict[str, ToolMeta] = dict(TOOL_REGISTRY)
    merged.update(discover_mcp_tools(root))
    return merged


def get_effective_criticality(
    tool_name: str,
    params: dict,
    registry: dict[str, ToolMeta] | None = None,
) -> str:
    """
    Some tools have dynamic criticality based on params.
    This function resolves the actual criticality for a specific call.
    """
    reg = registry if registry is not None else TOOL_REGISTRY
    meta = reg.get(tool_name)
    if not meta:
        return "MEDIUM"
    base = meta.criticality

    if tool_name == "scale_deployment":
        rules = (_CRITICALITY_YAML.get("dynamic_rules", {}) or {}).get("scale_deployment", {})
        replicas = params.get("replicas", 1)

        zero_rule = rules.get("replicas_to_critical", {}) or {}
        if zero_rule.get("replicas_equals") == replicas:
            return zero_rule.get("then_set_to_level", "CRITICAL")

        other_rule = rules.get("replicas_otherwise", {}) or {}
        return other_rule.get("then_set_to_level", "HIGH")

    return base


# ─────────────────────────────────────────────
# Stub tool implementations
# ─────────────────────────────────────────────

def get_pod_status(namespace: str, label_selector: str = "") -> dict:
    """Simulate kubectl get pods -n <namespace>"""
    pods = {
        "app": [
            {"name": "api-7d4b9c-bad1", "status": "CrashLoopBackOff", "restarts": 14, "age": "2h"},
            {"name": "api-7d4b9c-ok2", "status": "Running", "restarts": 0, "age": "2h"},
        ],
    }
    return {
        "namespace": namespace,
        "pods": pods.get(namespace, [{"name": "no-pods", "status": "Unknown", "restarts": 0, "age": "N/A"}]),
    }


def get_pod_logs(namespace: str, pod_name: str, lines: int = 100, since: str = "30m") -> dict:
    """Simulate kubectl logs <pod> -n <namespace>"""
    crash_logs = [
        "[ERROR] connection pool exhausted",
        "[ERROR] health check failed — shutting down",
        "panic: runtime error: invalid memory address or nil pointer dereference",
    ]
    normal_logs = [
        "[INFO]  2025-04-02T10:43:01Z Request processed: POST /v1/charge 200 45ms",
        "[INFO]  2025-04-02T10:43:02Z Request processed: GET /v1/status 200 3ms",
    ]
    logs = crash_logs if "CrashLoop" in pod_name or "bad1" in pod_name else normal_logs
    return {
        "pod": pod_name,
        "namespace": namespace,
        "since": since,
        "log_lines": logs[:lines],
    }


def get_deployment_info(namespace: str, deployment_name: str) -> dict:
    """Simulate kubectl get deployment -n <namespace>"""
    deployments = {
        ("app", "api"): {
            "name": "api",
            "namespace": "app",
            "desired_replicas": 2,
            "ready_replicas": 1,
            "available_replicas": 1,
            "image": "api:v1.0.0",
            "last_rollout": "2025-04-02T09:15:00Z",
            "conditions": ["Available=True", "Progressing=True"],
        },
    }
    key = (namespace, deployment_name)
    return deployments.get(key, {
        "name": deployment_name,
        "namespace": namespace,
        "desired_replicas": 1,
        "ready_replicas": 1,
        "available_replicas": 1,
        "image": "unknown:latest",
        "conditions": ["Available=True"],
    })


def query_metrics(query: str, time_range: str = "30m") -> dict:
    """Simulate PromQL query against Prometheus (see config/Observability.yaml)."""
    return {
        "query": query,
        "time_range": time_range,
        "results": [
            {
                "metric": {"namespace": "app", "pod": "api-7d4b9c-bad1"},
                "values": [
                    {"timestamp": "10:40", "value": "0.95"},
                    {"timestamp": "10:41", "value": "0.98"},
                    {"timestamp": "10:42", "value": "1.00"},  # maxed out
                ],
                "note": "CPU near 100% before crash — likely DB wait",
            }
        ],
    }


def query_logs(namespace: str, app: str, search_term: str, since: str = "30m") -> dict:
    """Simulate LogQL query against Grafana Loki"""
    matching = [
        f"[ERROR] api: {search_term} — error",
        "[ERROR] upstream timeout",
    ]
    return {
        "namespace": namespace,
        "app": app,
        "search_term": search_term,
        "since": since,
        "matches": matching if "connection" in search_term.lower() or "error" in search_term.lower() else [],
    }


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
    "get_pod_status":     get_pod_status,
    "get_pod_logs":       get_pod_logs,
    "get_deployment_info": get_deployment_info,
    "query_metrics":      query_metrics,
    "query_logs":         query_logs,
    "restart_deployment": restart_deployment,
    "scale_deployment":   scale_deployment,
    "rollback_deployment": rollback_deployment,
    "delete_pod":         delete_pod,
    "cordon_node":        cordon_node,
    "delete_deployment":  delete_deployment,
}


def dispatch_tool(tool_name: str, params: dict) -> dict:
    """Execute a tool by name with given params."""
    if tool_name.startswith("mcp:"):
        from mcp_bridge import call_mcp_tool

        return call_mcp_tool(REPO_ROOT, tool_name, params)
    if tool_name not in TOOL_FUNCTIONS:
        return {"error": f"Unknown tool: {tool_name}"}
    fn = TOOL_FUNCTIONS[tool_name]
    return fn(**params)
