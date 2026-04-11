import json
import logging
import time
import uuid

from ioss_common.sqs import get_sqs_client

from app.config import settings
from app.logging_setup import configure_logging
from app.services.notification_service import process_incident_notification

logger = logging.getLogger(__name__)


def _process_message(message: dict, config=settings) -> None:
    body = json.loads(message["Body"])
    incident_id = body["incident_id"]
    lease_owner = str(uuid.uuid4())
    logger.info(
        "Parsed incident notification SQS message incident_id=%s lease_owner=%s receipt_body=%s",
        incident_id,
        lease_owner,
        message["Body"],
    )
    result = process_incident_notification(incident_id, lease_owner=lease_owner, config=config)
    logger.info(
        "Completed incident notification SQS message incident_id=%s lease_owner=%s result=%s",
        incident_id,
        lease_owner,
        result,
    )


def process_available_messages_once(sqs_client, config=settings) -> int:
    response = sqs_client.receive_message(
        QueueUrl=config.SQS_NOTIFICATION_QUEUE_URL,
        MaxNumberOfMessages=1,
        WaitTimeSeconds=config.SQS_WAIT_TIME_SECONDS,
        VisibilityTimeout=config.SQS_VISIBILITY_TIMEOUT_SECONDS,
    )
    messages = response.get("Messages", [])

    for message in messages:
        logger.info(
            "Received incident notification SQS message receipt_handle=%s body=%s",
            message["ReceiptHandle"],
            message["Body"],
        )
        try:
            _process_message(message, config=config)
            logger.info(
                "Processed incident notification SQS message receipt_handle=%s",
                message["ReceiptHandle"],
            )
            sqs_client.delete_message(
                QueueUrl=config.SQS_NOTIFICATION_QUEUE_URL,
                ReceiptHandle=message["ReceiptHandle"],
            )
            logger.info(
                "Deleted incident notification SQS message receipt_handle=%s",
                message["ReceiptHandle"],
            )
        except Exception as exc:
            logger.exception(
                "Failed to process incident notification receipt_handle=%s body=%s error=%s",
                message["ReceiptHandle"],
                message["Body"],
                exc,
            )

    return len(messages)


def run_worker() -> None:
    configure_logging()
    if not settings.SQS_NOTIFICATION_QUEUE_URL:
        raise RuntimeError(
            "SQS_NOTIFICATION_QUEUE_URL must be configured for the incident notification worker"
        )

    sqs_client = get_sqs_client(config=settings)
    logger.info("Starting incident notification SQS poll loop")

    while True:
        try:
            process_available_messages_once(sqs_client, config=settings)
        except Exception as exc:
            logger.exception("Incident notification poll loop error: %s", exc)
            time.sleep(5)


if __name__ == "__main__":
    run_worker()
