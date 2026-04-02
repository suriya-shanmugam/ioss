from typing import Dict

import boto3

from app.config import settings


def _get_client_config() -> dict:
    config = {"region_name": settings.AWS_REGION}

    if settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
        config["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
        config["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY

    return config


def get_ses_client():
    return boto3.client("sesv2", **_get_client_config())


def _incident_url(incident_id: str) -> str:
    base_url = settings.FRONTEND_BASE_URL.rstrip("/")
    if not base_url:
        return incident_id
    return f"{base_url}/incidents/{incident_id}"


def build_incident_email_content(incident: Dict) -> tuple[str, str]:
    incident_id = incident["incident_id"]
    alert_name = incident.get("alert_name", "Incident")
    severity = incident.get("severity", "unknown")
    created_at = incident.get("created_at", "")
    annotations = incident.get("grafana_metadata", {}).get("annotations", {})
    summary = annotations.get("summary") or annotations.get("description") or "No summary provided."
    incident_url = _incident_url(incident_id)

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


def send_incident_notification_email(recipient_email: str, incident: Dict) -> None:
    subject, body = build_incident_email_content(incident)
    print(f"[Email] Preparing notification -> {recipient_email}\nSubject: {subject}\n\n{body}")

    if settings.EMAIL_PROVIDER == "log":
        print(f"[Email] LOG provider sent notification for {recipient_email}")
        return

    if settings.EMAIL_PROVIDER != "ses":
        raise ValueError(f"Unsupported EMAIL_PROVIDER: {settings.EMAIL_PROVIDER}")

    if not settings.AWS_SES_FROM_EMAIL:
        raise ValueError("AWS_SES_FROM_EMAIL must be configured when EMAIL_PROVIDER=ses")

    from_email = settings.AWS_SES_FROM_EMAIL
    if settings.AWS_SES_FROM_NAME:
        from_email = f"{settings.AWS_SES_FROM_NAME} <{settings.AWS_SES_FROM_EMAIL}>"

    get_ses_client().send_email(
        FromEmailAddress=from_email,
        Destination={"ToAddresses": [recipient_email]},
        Content={
            "Simple": {
                "Subject": {"Data": subject},
                "Body": {"Text": {"Data": body}},
            }
        },
    )
    print(f"[Email] SES provider sent notification for {recipient_email}")
