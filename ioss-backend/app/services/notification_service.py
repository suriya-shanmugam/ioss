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


def process_incident_email_notification(incident_id: str, lease_owner: str) -> str:
    if not settings.EMAIL_NOTIFICATIONS_ENABLED:
        print(f"[Notifications] Email notifications disabled; skipping incident {incident_id}")
        return "disabled"

    incident = get_incident_detail(incident_id)
    if not incident:
        print(f"[Notifications] Incident {incident_id} not found; skipping")
        return "missing"

    if incident.get("status") == "resolved":
        print(f"[Notifications] Incident {incident_id} resolved; no email sent")
        return "resolved"

    if not acquire_incident_email_notification_lease(
        incident_id, lease_owner, settings.EMAIL_NOTIFICATION_LEASE_SECONDS
    ):
        print(f"[Notifications] Incident {incident_id} already processed or lease is still active")
        return "already_processed"

    try:
        incident = get_incident_detail(incident_id)
        if not incident or incident.get("status") == "resolved":
            complete_incident_email_notification(incident_id, lease_owner, 0)
            print(
                f"[Notifications] Incident {incident_id} resolved before send; workflow completed"
            )
            return "resolved"

        recipients = list_email_notification_recipients()

        for recipient in recipients:
            send_incident_notification_email(recipient, incident)

        complete_incident_email_notification(incident_id, lease_owner, len(recipients))
        print(
            f"[Notifications] Completed email notification workflow for {incident_id} "
            f"with {len(recipients)} recipients"
        )
        return "sent"
    except Exception:
        release_incident_email_notification_lease(incident_id, lease_owner)
        raise
