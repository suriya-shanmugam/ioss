"""
Resolve runbook text for a Grafana-style alert using run_book/index.yaml.
"""

from pathlib import Path
from typing import Any


def _load_yaml(path: Path) -> dict[str, Any]:
    try:
        import yaml
    except Exception as e:
        raise ImportError("PyYAML is required to load run_book/index.yaml.") from e
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text()) or {}


def _alertname_from_alert(alert: dict) -> str:
    name = alert.get("alertname")
    if isinstance(name, str) and name.strip():
        return name.strip()
    labels = alert.get("labels") or {}
    if isinstance(labels, dict):
        for key in ("alertname", "alertName", "alert_rule_name"):
            v = labels.get(key)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return ""


_INCIDENT_KEYWORDS: list[tuple[str, str]] = [
    ("ImagePullBackOff", "PodImagePullBackOff.md"),
    ("imagepullbackoff", "PodImagePullBackOff.md"),
    ("ErrImagePull", "PodImagePullBackOff.md"),
    ("errimagepull", "PodImagePullBackOff.md"),
    ("image pull", "PodImagePullBackOff.md"),
    ("invalid image", "PodImagePullBackOff.md"),
    # Pending / Unschedulable must be checked before OOMKilled: impossible resource
    # requests produce Pending pods (never scheduled), not runtime memory kills.
    # "Insufficient cpu/memory" are Kubernetes scheduler event messages.
    ("PendingResourceExhaustion", "PodPendingUnschedulable.md"),
    ("Unschedulable", "PodPendingUnschedulable.md"),
    ("unschedulable", "PodPendingUnschedulable.md"),
    ("Insufficient cpu", "PodPendingUnschedulable.md"),
    ("resource requests too", "PodPendingUnschedulable.md"),
    ("resource exhaustion", "PodPendingUnschedulable.md"),
    # OOMKilled must be checked before CrashLoopBackOff: OOMKilled always surfaces as
    # CrashLoopBackOff, so incident summaries commonly contain both terms. Checking OOM
    # first ensures the more-specific runbook wins.
    ("OOMKilled", "PodOOMKilled.md"),
    ("oomkilled", "PodOOMKilled.md"),
    ("OOM killed", "PodOOMKilled.md"),
    ("out of memory", "PodOOMKilled.md"),
    ("memory limit exceeded", "PodOOMKilled.md"),
    ("memory exhaustion", "PodOOMKilled.md"),
    ("CrashLoopBackOff", "PodCrashLoopBackOff.md"),
    ("crashloopbackoff", "PodCrashLoopBackOff.md"),
    ("crash loop", "PodCrashLoopBackOff.md"),
    # PVCFull must be checked before generic disk/storage terms to avoid false matches.
    ("PVCFull", "PVCFull.md"),
    ("pvc full", "PVCFull.md"),
    ("pvc-full", "PVCFull.md"),
    ("pvcfull", "PVCFull.md"),
    ("disk full", "PVCFull.md"),
    ("no space left", "PVCFull.md"),
    ("volume full", "PVCFull.md"),
    ("storage full", "PVCFull.md"),
    ("pvc-filler", "PVCFull.md"),
    ("DiskPressure", "PVCFull.md"),
    ("disk pressure", "PVCFull.md"),
]


def _hypothesis_category(diagnosis_context: dict | None) -> str:
    if not diagnosis_context or not isinstance(diagnosis_context, dict):
        return ""
    hypothesis = diagnosis_context.get("hypothesis") or {}
    category = hypothesis.get("category") or ""
    return category.strip().lower().replace("-", "_").replace(" ", "_") if category else ""


def _keyword_match(diagnosis_context: dict | None) -> str | None:
    """
    Scan incident_summary and hypothesis.statement for known Kubernetes fault state
    names. Returns a runbook filename if matched, None otherwise.
    This handles cases where the LLM uses a generic hypothesis category (e.g.
    "Configuration") that doesn't map to a specific runbook via by_hypothesis_category.
    """
    if not diagnosis_context or not isinstance(diagnosis_context, dict):
        return None
    texts = [
        diagnosis_context.get("incident_summary") or "",
        (diagnosis_context.get("hypothesis") or {}).get("statement") or "",
    ]
    combined = " ".join(texts).lower()
    for keyword, filename in _INCIDENT_KEYWORDS:
        if keyword.lower() in combined:
            return filename
    return None


def resolve_runbook(
    repo_root: Path,
    alert: dict,
    diagnosis_context: dict | None = None,
) -> tuple[str, str]:
    """
    Returns (source_label, runbook_markdown_text).
    source_label describes which file was used, for logging.

    Resolution order:
    1. alert.alertname → by_alertname in index.yaml
    2. diagnosis_context.hypothesis.category → by_hypothesis_category in index.yaml
    3. keyword scan of incident_summary + hypothesis.statement → _INCIDENT_KEYWORDS
    4. default runbook
    """
    run_book_dir = repo_root / "run_book"
    index = _load_yaml(run_book_dir / "index.yaml")
    by_alertname = index.get("by_alertname") or {}
    by_hypothesis_category = index.get("by_hypothesis_category") or {}
    default_file = index.get("default", "default.md")

    alertname = _alertname_from_alert(alert)
    filename = None

    if alertname and isinstance(by_alertname, dict):
        filename = by_alertname.get(alertname)

    if not filename:
        category = _hypothesis_category(diagnosis_context)
        if category and isinstance(by_hypothesis_category, dict):
            filename = by_hypothesis_category.get(category)

    if not filename:
        filename = _keyword_match(diagnosis_context)

    if not filename:
        filename = default_file

    path = run_book_dir / filename
    if not path.exists():
        fallback = run_book_dir / default_file
        if fallback.exists():
            return f"default ({fallback.name})", fallback.read_text()
        return f"missing ({filename})", (
            f"(Runbook file not found: {filename}. "
            f"Add it under run_book/ or update run_book/index.yaml.)"
        )

    return path.name, path.read_text()
