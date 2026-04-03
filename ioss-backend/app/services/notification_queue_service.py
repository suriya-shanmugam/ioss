import json

from app.config import settings
from app.services.sqs_service import get_sqs_client


def enqueue_incident_email_notification(incident_id: str, config=settings) -> None:
    if not config.EMAIL_NOTIFICATIONS_ENABLED:
        print(f"[Notifications] Email notifications disabled; skipping queue for {incident_id}")
        return

    if not config.SQS_EMAIL_QUEUE_URL:
        print(
            f"[Notifications] SQS_EMAIL_QUEUE_URL not configured; skipping queue for {incident_id}"
        )
        return

    get_sqs_client(config=config).send_message(
        QueueUrl=config.SQS_EMAIL_QUEUE_URL,
        DelaySeconds=config.EMAIL_NOTIFICATION_DELAY_SECONDS,
        MessageBody=json.dumps({"incident_id": incident_id}),
    )
    print(f"[Notifications] Enqueued delayed email notification for {incident_id}")
