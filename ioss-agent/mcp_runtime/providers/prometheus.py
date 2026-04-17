from __future__ import annotations

from typing import Any

from config import get_config

from mcp_runtime.types import ValidationResult

METRICS_TOOL_NAMES = frozenset({"query_prometheus"})


def validate_prometheus_call(args: dict[str, Any]) -> ValidationResult:
    config = get_config()
    datasource_uid = config.grafana.prometheus_datasource_uid
    normalized = dict(args)
    if datasource_uid:
        existing = normalized.get("datasourceUid")
        if existing is None:
            normalized["datasourceUid"] = datasource_uid
        elif str(existing) != datasource_uid:
            return ValidationResult(
                False,
                normalized,
                "Prometheus datasourceUid "
                f"'{existing}' does not match configured datasource '{datasource_uid}'.",
            )
    return ValidationResult(True, normalized)
