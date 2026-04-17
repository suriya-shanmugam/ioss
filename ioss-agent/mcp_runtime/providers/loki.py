from __future__ import annotations

from typing import Any

from config import get_config

from mcp_runtime.types import ValidationResult

LOG_TOOL_NAMES = frozenset({"query_loki_logs"})


def validate_loki_call(args: dict[str, Any]) -> ValidationResult:
    config = get_config()
    datasource_uid = config.grafana.loki_datasource_uid
    normalized = dict(args)
    if datasource_uid:
        existing = normalized.get("datasourceUid")
        if existing is None:
            normalized["datasourceUid"] = datasource_uid
        elif str(existing) != datasource_uid:
            return ValidationResult(
                False,
                normalized,
                f"Loki datasourceUid '{existing}' does not match configured datasource '{datasource_uid}'.",
            )

    limit = normalized.get("limit")
    if isinstance(limit, int):
        normalized["limit"] = min(limit, max(config.log_query_limit, 1))
    elif limit is None and config.log_query_limit > 0:
        normalized["limit"] = config.log_query_limit
    return ValidationResult(True, normalized)
