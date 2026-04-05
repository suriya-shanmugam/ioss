import logging
from typing import Dict

import boto3

from app.config import settings

logger = logging.getLogger(__name__)


def _get_client_config(config=settings) -> dict:
    client_config = {"region_name": config.AWS_REGION}

    if config.AWS_ACCESS_KEY_ID and config.AWS_SECRET_ACCESS_KEY:
        client_config["aws_access_key_id"] = config.AWS_ACCESS_KEY_ID
        client_config["aws_secret_access_key"] = config.AWS_SECRET_ACCESS_KEY

    return client_config


def get_ses_client(config=settings):
    return boto3.client("sesv2", **_get_client_config(config=config))


def _incident_url(incident_id: str, config=settings) -> str:
    base_url = config.FRONTEND_BASE_URL.rstrip("/")
    if not base_url:
        return incident_id
    return f"{base_url}/incidents/{incident_id}"


def build_incident_email_content(incident: Dict, config=settings) -> tuple[str, str]:
    incident_id = incident["incident_id"]
    alert_name = incident.get("alert_name", "Incident")
    severity = incident.get("severity", "unknown")
    created_at = incident.get("created_at", "")
    annotations = incident.get("grafana_metadata", {}).get("annotations", {})
    summary = annotations.get("summary") or annotations.get("description") or "No summary provided."
    incident_url = _incident_url(incident_id, config=config)

    subject = f"[IOSS] Unresolved incident: {alert_name} ({severity})"
    body = "\n".join(
        [
            f"Incident {incident_id} has not been resolved automatically.",
            "",
            f"Alert: {alert_name}",
            f"Severity: {severity}",
            f"Created At: {created_at}",
            f"Summary: {summary}",
            "",
            f"View incident: {incident_url}",
        ]
    )

    return subject, body


def send_incident_notification_email(recipient_email: str, incident: Dict, config=settings) -> None:
    subject, body = build_incident_email_content(incident, config=config)
    logger.info(
        "Preparing incident notification email recipient=%s incident_id=%s subject=%s body=%s",
        recipient_email,
        incident["incident_id"],
        subject,
        body,
    )

    if config.EMAIL_PROVIDER == "log":
        logger.info("Sent incident notification via log provider recipient=%s", recipient_email)
        return

    if config.EMAIL_PROVIDER != "ses":
        raise ValueError(f"Unsupported EMAIL_PROVIDER: {config.EMAIL_PROVIDER}")

    if not config.AWS_SES_FROM_EMAIL:
        raise ValueError("AWS_SES_FROM_EMAIL must be configured when EMAIL_PROVIDER=ses")

    from_email = config.AWS_SES_FROM_EMAIL
    if config.AWS_SES_FROM_NAME:
        from_email = f"{config.AWS_SES_FROM_NAME} <{config.AWS_SES_FROM_EMAIL}>"

    get_ses_client(config=config).send_email(
        FromEmailAddress=from_email,
        Destination={"ToAddresses": [recipient_email]},
        Content={
            "Simple": {
                "Subject": {"Data": subject},
                "Body": {"Text": {"Data": body}},
            }
        },
    )
    logger.info("Sent incident notification via SES recipient=%s", recipient_email)
