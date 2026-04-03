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


def resolve_runbook(repo_root: Path, alert: dict) -> tuple[str, str]:
    """
    Returns (source_label, runbook_markdown_text).
    source_label describes which file was used, for logging.
    """
    run_book_dir = repo_root / "run_book"
    index = _load_yaml(run_book_dir / "index.yaml")
    by_alertname = index.get("by_alertname") or {}
    default_file = index.get("default", "default.md")

    alertname = _alertname_from_alert(alert)
    filename = None
    if alertname and isinstance(by_alertname, dict):
        filename = by_alertname.get(alertname)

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
