from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from typing import Any

import yaml

from mcp_runtime.types import ToolCallContext

MAX_TEXT_CHARS = 12000
MAX_LIST_ITEMS = 50
MAX_DICT_ITEMS = 100
YAML_TOOL_NAMES = frozenset(
    {
        "configuration_view",
        "events_list",
        "pods_get",
        "resources_get",
    }
)


class ResultShaper:
    """Model-facing result shaping boundary for MCP tool responses."""

    def shape(self, _ctx: ToolCallContext, _tool_name: str, raw_result: Any) -> Any:
        raise NotImplementedError


class NoopResultShaper(ResultShaper):
    """Legacy passthrough shaper used only when explicitly requested."""

    def shape(self, _ctx: ToolCallContext, _tool_name: str, raw_result: Any) -> Any:
        return raw_result


class MinimalResultShaper(ResultShaper):
    """Minimal deterministic shaping for MCP tool results."""

    def shape(self, _ctx: ToolCallContext, tool_name: str, raw_result: Any) -> dict[str, Any]:
        warnings: list[str] = []
        normalized = _normalize(raw_result)

        if not _looks_like_mcp_result(normalized):
            content = _truncate_value(normalized, warnings)
            return {
                "kind": _base_kind(tool_name, content),
                "content": content,
                "warnings": warnings,
            }

        structured_content = normalized.get("structuredContent")
        if structured_content is not None:
            content = _truncate_value(structured_content, warnings)
            if normalized.get("isError"):
                warnings.append("tool returned isError=true")
            return {
                "kind": _base_kind(tool_name, content),
                "content": content,
                "warnings": warnings,
            }

        content_blocks = normalized.get("content") or []
        text_blocks = _extract_text_blocks(content_blocks)

        decoded: Any = None
        if len(text_blocks) == 1:
            decoded = _decode_json_text(text_blocks[0], warnings)
            if decoded is None and tool_name in YAML_TOOL_NAMES:
                decoded = _decode_yaml_text(text_blocks[0], warnings)

        if decoded is None:
            decoded = _truncate_value(_coalesce_text_blocks(text_blocks), warnings)
            if text_blocks:
                warnings.append("opaque text")

        if normalized.get("isError"):
            warnings.append("tool returned isError=true")

        return {
            "kind": _base_kind(tool_name, decoded),
            "content": decoded,
            "warnings": warnings,
        }


def _normalize(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        try:
            return value.model_dump(mode="json")
        except TypeError:
            return value.model_dump()
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, dict):
        return {k: _normalize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize(v) for v in value]
    if isinstance(value, tuple):
        return [_normalize(v) for v in value]
    return value


def _looks_like_mcp_result(value: Any) -> bool:
    return isinstance(value, dict) and "content" in value and "isError" in value


def _extract_text_blocks(content_blocks: list[Any]) -> list[str]:
    texts: list[str] = []
    for block in content_blocks:
        if isinstance(block, dict) and block.get("type") == "text":
            text = block.get("text")
            if isinstance(text, str):
                texts.append(text)
    return texts


def _decode_json_text(text: str, warnings: list[str]) -> Any | None:
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    warnings.append("parsed from json text")
    return _truncate_value(parsed, warnings)


def _decode_yaml_text(text: str, warnings: list[str]) -> Any | None:
    try:
        documents = [doc for doc in yaml.safe_load_all(text) if doc is not None]
    except yaml.YAMLError:
        return None
    warnings.append("parsed from yaml text")
    if not documents:
        return _truncate_value(text, warnings)
    if len(documents) == 1:
        return _truncate_value(documents[0], warnings)
    return _truncate_value(documents, warnings)


def _coalesce_text_blocks(text_blocks: list[str]) -> str:
    if not text_blocks:
        return ""
    if len(text_blocks) == 1:
        return text_blocks[0]
    return "\n\n".join(text_blocks)


def _truncate_value(value: Any, warnings: list[str]) -> Any:
    if isinstance(value, str):
        if len(value) > MAX_TEXT_CHARS:
            warnings.append("truncated")
            return value[:MAX_TEXT_CHARS]
        return value
    if isinstance(value, list):
        truncated = len(value) > MAX_LIST_ITEMS
        items = [_truncate_value(item, warnings) for item in value[:MAX_LIST_ITEMS]]
        if truncated:
            warnings.append("truncated")
        return items
    if isinstance(value, dict):
        keys = list(value.keys())
        truncated = len(keys) > MAX_DICT_ITEMS
        limited_keys = keys[:MAX_DICT_ITEMS]
        shaped = {key: _truncate_value(value[key], warnings) for key in limited_keys}
        if truncated:
            warnings.append("truncated")
        return shaped
    return value


def _base_kind(tool_name: str, content: Any) -> str:
    if tool_name.startswith("query_loki") or tool_name.startswith("list_loki"):
        prefix = "loki"
    elif tool_name.startswith("query_prometheus"):
        prefix = "prometheus"
    elif tool_name.startswith(
        ("pods_", "events_", "resources_", "configuration_", "namespaces_", "nodes_")
    ):
        prefix = "kubernetes"
    else:
        prefix = "tool"

    if isinstance(content, str):
        suffix = "text"
    elif isinstance(content, (list, dict)):
        suffix = "structured"
    else:
        suffix = "value"
    return f"{prefix}_{suffix}"
