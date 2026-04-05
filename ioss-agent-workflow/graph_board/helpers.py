"""Small utilities: alert → IncidentContext, tool list text, LLM response text."""

from __future__ import annotations

from incident_board.models import IncidentContext


def tool_registry_lines(registry: dict) -> str:
    """Tool names and descriptions for the planner; criticality is applied at runtime from config."""
    return "\n".join(
        f"- {name}: {meta.description}"
        for name, meta in sorted(registry.items(), key=lambda kv: kv[0])
    )


def incident_context_from_alert(alert: dict) -> IncidentContext:
    return IncidentContext(
        incident_id=str(alert.get("fingerprint") or alert.get("alertname") or "unknown"),
        title=str(alert.get("alertname") or "Incident"),
        description=str(alert.get("description") or alert.get("summary") or ""),
        severity=str(alert.get("severity") or "unknown"),
        metadata=dict(alert),
    )


def text_from_llm_response(response: object) -> str:
    if hasattr(response, "content"):
        return str(response.content)
    return str(response)
