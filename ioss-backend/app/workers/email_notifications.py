import json
import time
import uuid

from app.config import settings
from app.services.notification_queue_service import get_sqs_client
from app.services.notification_service import process_incident_email_notification


def _process_message(message: dict, config=settings) -> None:
    body = json.loads(message["Body"])
    incident_id = body["incident_id"]
    process_incident_email_notification(incident_id, lease_owner=str(uuid.uuid4()), config=config)


def process_available_messages_once(sqs_client, config=settings) -> int:
    response = sqs_client.receive_message(
        QueueUrl=config.SQS_EMAIL_QUEUE_URL,
        MaxNumberOfMessages=1,
        WaitTimeSeconds=config.SQS_WAIT_TIME_SECONDS,
        VisibilityTimeout=config.SQS_VISIBILITY_TIMEOUT_SECONDS,
    )
    messages = response.get("Messages", [])

    for message in messages:
        try:
            _process_message(message, config=config)
            sqs_client.delete_message(
                QueueUrl=config.SQS_EMAIL_QUEUE_URL,
                ReceiptHandle=message["ReceiptHandle"],
            )
        except Exception as exc:
            print(f"[Notifications Worker] Failed to process message: {exc}")

    return len(messages)


def run_worker() -> None:
    if not settings.SQS_EMAIL_QUEUE_URL:
        raise RuntimeError(
            "SQS_EMAIL_QUEUE_URL must be configured for the email notification worker"
        )

    sqs_client = get_sqs_client(config=settings)
    print("[Notifications Worker] Starting SQS poll loop")

    while True:
        try:
            process_available_messages_once(sqs_client, config=settings)
        except Exception as exc:
            print(f"[Notifications Worker] Poll loop error: {exc}")
            time.sleep(5)


if __name__ == "__main__":
    run_worker()
