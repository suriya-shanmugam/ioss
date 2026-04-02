import json
import time
import uuid

from app.config import settings
from app.services.notification_queue_service import get_sqs_client
from app.services.notification_service import process_incident_email_notification


def _process_message(message: dict) -> None:
    body = json.loads(message["Body"])
    incident_id = body["incident_id"]
    process_incident_email_notification(incident_id, lease_owner=str(uuid.uuid4()))


def run_worker() -> None:
    if not settings.SQS_EMAIL_QUEUE_URL:
        raise RuntimeError(
            "SQS_EMAIL_QUEUE_URL must be configured for the email notification worker"
        )

    sqs_client = get_sqs_client()
    print("[Notifications Worker] Starting SQS poll loop")

    while True:
        try:
            response = sqs_client.receive_message(
                QueueUrl=settings.SQS_EMAIL_QUEUE_URL,
                MaxNumberOfMessages=1,
                WaitTimeSeconds=settings.SQS_WAIT_TIME_SECONDS,
                VisibilityTimeout=settings.SQS_VISIBILITY_TIMEOUT_SECONDS,
            )
            messages = response.get("Messages", [])

            if not messages:
                continue

            for message in messages:
                try:
                    _process_message(message)
                    sqs_client.delete_message(
                        QueueUrl=settings.SQS_EMAIL_QUEUE_URL,
                        ReceiptHandle=message["ReceiptHandle"],
                    )
                except Exception as exc:
                    print(f"[Notifications Worker] Failed to process message: {exc}")
        except Exception as exc:
            print(f"[Notifications Worker] Poll loop error: {exc}")
            time.sleep(5)


if __name__ == "__main__":
    run_worker()
