import json
import logging

from ioss_common.sqs import get_sqs_client

from app.config import settings

logger = logging.getLogger(__name__)


def enqueue_incident_email_notification(incident_id: str, config=settings) -> None:
    if not config.EMAIL_NOTIFICATIONS_ENABLED:
        logger.info("Email notifications disabled; skipping queue for incident_id=%s", incident_id)
        return

    if not config.SQS_EMAIL_QUEUE_URL:
        logger.info(
            "SQS_EMAIL_QUEUE_URL not configured; skipping email queue for incident_id=%s",
            incident_id,
        )
        return

    message_body = json.dumps({"incident_id": incident_id})
    logger.info(
        "Enqueuing delayed email notification incident_id=%s delay_seconds=%s body=%s",
        incident_id,
        config.EMAIL_NOTIFICATION_DELAY_SECONDS,
        message_body,
    )
    response = get_sqs_client(config=config).send_message(
        QueueUrl=config.SQS_EMAIL_QUEUE_URL,
        DelaySeconds=config.EMAIL_NOTIFICATION_DELAY_SECONDS,
        MessageBody=message_body,
    )
    logger.info(
        "Enqueued delayed email notification incident_id=%s sqs_message_id=%s",
        incident_id,
        response.get("MessageId"),
    )
