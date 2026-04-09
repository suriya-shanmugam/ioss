import logging

import boto3

from app.config import settings
from app.models import IncidentDetail

logger = logging.getLogger(__name__)


def _get_client_config(config=settings) -> dict:
    client_config = {"region_name": config.AWS_REGION}

    if config.AWS_ACCESS_KEY_ID and config.AWS_SECRET_ACCESS_KEY:
        client_config["aws_access_key_id"] = config.AWS_ACCESS_KEY_ID
        client_config["aws_secret_access_key"] = config.AWS_SECRET_ACCESS_KEY

    return client_config


def get_ses_client(config=settings):
    logger.info(
        "Creating SES client region=%s has_static_credentials=%s",
        config.AWS_REGION,
        bool(config.AWS_ACCESS_KEY_ID and config.AWS_SECRET_ACCESS_KEY),
    )
    return boto3.client("sesv2", **_get_client_config(config=config))


def _incident_url(incident_id: str, config=settings) -> str:
    base_url = config.FRONTEND_BASE_URL.rstrip("/")
    if not base_url:
        return incident_id
    return f"{base_url}/incidents/{incident_id}"


def build_incident_email_content(incident: IncidentDetail, config=settings) -> tuple[str, str]:
    incident_id = incident.incident_id
    alert_name = incident.alert_name
    severity = incident.severity
    created_at = incident.created_at
    annotations = incident.grafana_metadata.get("annotations", {})
    summary = annotations.get("summary") or annotations.get("description") or "No summary provided."
    incident_url = _incident_url(incident_id, config=config)

    subject = f"[IOSS] Unresolved incident: {alert_name}"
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


def send_incident_notification_email(
    recipient_email: str, incident: IncidentDetail, config=settings
) -> None:
    subject, body = build_incident_email_content(incident, config=config)
    incident_url = _incident_url(incident.incident_id, config=config)
    logger.info(
        "Preparing incident notification email recipient=%s incident_id=%s provider=%s subject=%s incident_url=%s body=%s",
        recipient_email,
        incident.incident_id,
        config.EMAIL_PROVIDER,
        subject,
        incident_url,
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

    logger.info(
        "Sending incident notification via SES recipient=%s incident_id=%s from_email=%s",
        recipient_email,
        incident.incident_id,
        from_email,
    )
    try:
        response = get_ses_client(config=config).send_email(
            FromEmailAddress=from_email,
            Destination={"ToAddresses": [recipient_email]},
            Content={
                "Simple": {
                    "Subject": {"Data": subject},
                    "Body": {"Text": {"Data": body}},
                }
            },
        )
    except Exception:
        logger.exception(
            "Failed incident notification via SES recipient=%s incident_id=%s from_email=%s",
            recipient_email,
            incident.incident_id,
            from_email,
        )
        raise

    logger.info(
        "Sent incident notification via SES recipient=%s incident_id=%s message_id=%s",
        recipient_email,
        incident.incident_id,
        response.get("MessageId", ""),
    )
