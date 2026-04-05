import logging

from boto3.dynamodb.conditions import Attr

from app.config import settings
from app.db.dynamo import get_users_table
from app.services.email_service import send_incident_notification_email
from app.services.incident_service import (
    acquire_incident_email_notification_lease,
    complete_incident_email_notification,
    get_incident_detail,
    release_incident_email_notification_lease,
)

logger = logging.getLogger(__name__)


def list_email_notification_recipients() -> list[str]:
    users_table = get_users_table()
    recipients = []
    scan_kwargs = {
        "FilterExpression": Attr("email_opt_in").eq(True)
        & Attr("email").exists()
        & Attr("email").ne("")
    }

    while True:
        response = users_table.scan(**scan_kwargs)
        recipients.extend(item["email"] for item in response.get("Items", []))

        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            break

        scan_kwargs["ExclusiveStartKey"] = last_key

    return sorted(set(recipients))


def _get_incident_skip_reason(incident_id: str, incident: dict | None) -> str | None:
    if not incident:
        logger.info("Incident not found; skipping email notification incident_id=%s", incident_id)
        return "missing"

    if incident.get("status") == "resolved":
        logger.info("Incident resolved; no email sent incident_id=%s", incident_id)
        return "resolved"

    return None


def _send_incident_notifications(incident: dict, recipients: list[str], config=settings) -> int:
    for recipient in recipients:
        send_incident_notification_email(recipient, incident, config=config)

    return len(recipients)


def _process_leased_incident_email_notification(
    incident_id: str, lease_owner: str, config=settings
) -> str:
    incident = get_incident_detail(incident_id)
    skip_reason = _get_incident_skip_reason(incident_id, incident)
    if skip_reason:
        complete_incident_email_notification(incident_id, lease_owner, 0)
        logger.info(
            "Incident email workflow skipped after lease incident_id=%s skip_reason=%s",
            incident_id,
            skip_reason,
        )
        return skip_reason

    recipients = list_email_notification_recipients()
    logger.info(
        "Sending incident email notifications incident_id=%s recipient_count=%s recipients=%s",
        incident_id,
        len(recipients),
        recipients,
    )
    recipient_count = _send_incident_notifications(incident, recipients, config=config)

    complete_incident_email_notification(incident_id, lease_owner, recipient_count)
    logger.info(
        "Completed email notification workflow incident_id=%s recipient_count=%s",
        incident_id,
        recipient_count,
    )
    return "sent"


def process_incident_email_notification(incident_id: str, lease_owner: str, config=settings) -> str:
    if not config.EMAIL_NOTIFICATIONS_ENABLED:
        logger.info("Email notifications disabled; skipping incident_id=%s", incident_id)
        return "disabled"

    incident = get_incident_detail(incident_id)
    skip_reason = _get_incident_skip_reason(incident_id, incident)
    if skip_reason:
        return skip_reason

    logger.info(
        "Attempting to acquire incident email notification lease incident_id=%s lease_owner=%s",
        incident_id,
        lease_owner,
    )
    if not acquire_incident_email_notification_lease(
        incident_id, lease_owner, config.EMAIL_NOTIFICATION_LEASE_SECONDS
    ):
        logger.info(
            "Incident email notification already processed or lease still active incident_id=%s "
            "lease_owner=%s",
            incident_id,
            lease_owner,
        )
        return "already_processed"

    try:
        logger.info(
            "Acquired incident email notification lease incident_id=%s lease_owner=%s",
            incident_id,
            lease_owner,
        )
        return _process_leased_incident_email_notification(incident_id, lease_owner, config=config)
    except Exception:
        release_incident_email_notification_lease(incident_id, lease_owner)
        logger.exception(
            "Released incident email notification lease after failure incident_id=%s lease_owner=%s",
            incident_id,
            lease_owner,
        )
        raise
