import logging

import httpx

from app.config import settings
from app.models import IncidentDetail

logger = logging.getLogger(__name__)


def _incident_url(incident_id: str, config=settings) -> str:
    base_url = config.FRONTEND_BASE_URL.rstrip("/")
    if not base_url:
        return incident_id
    return f"{base_url}/incidents/{incident_id}"


def build_incident_slack_text(incident: IncidentDetail, assignee_line: str, config=settings) -> str:
    annotations = incident.grafana_metadata.get("annotations", {})
    summary = annotations.get("summary") or annotations.get("description") or "No summary provided."
    incident_url = _incident_url(incident.incident_id, config=config)

    return "\n".join(
        [
            f":rotating_light: *[IOSS] Unresolved incident: {incident.alert_name}*",
            assignee_line,
            f"*Incident:* {incident.incident_id}",
            f"*Severity:* {incident.severity}",
            f"*Created At:* {incident.created_at}",
            f"*Summary:* {summary}",
            f"*View incident:* {incident_url}",
        ]
    )


def send_incident_notification_slack_message(
    channel_id: str, incident: IncidentDetail, assignee_line: str, config=settings
) -> None:
    if not config.SLACK_BOT_TOKEN:
        raise ValueError("SLACK_BOT_TOKEN must be configured when Slack notifications are enabled")

    text = build_incident_slack_text(incident, assignee_line, config=config)
    url = f"{config.SLACK_API_BASE_URL.rstrip('/')}/chat.postMessage"
    payload = {"channel": channel_id, "text": text}

    logger.info(
        "Sending incident notification to Slack channel=%s incident_id=%s assignee_line=%s",
        channel_id,
        incident.incident_id,
        assignee_line,
    )

    with httpx.Client(timeout=30.0) as client:
        response = client.post(
            url,
            headers={
                "Authorization": f"Bearer {config.SLACK_BOT_TOKEN}",
                "Content-Type": "application/json; charset=utf-8",
            },
            json=payload,
        )
        response.raise_for_status()
        response_payload = response.json()

    if not response_payload.get("ok"):
        raise ValueError(f"Slack API returned ok=false: {response_payload.get('error', 'unknown')}")

    logger.info(
        "Sent incident notification to Slack channel=%s incident_id=%s ts=%s",
        channel_id,
        incident.incident_id,
        response_payload.get("ts", ""),
    )
