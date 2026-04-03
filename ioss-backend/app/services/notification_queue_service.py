import json

import boto3

from app.config import settings


def _get_client_config(config=settings) -> dict:
    client_config = {"region_name": config.AWS_REGION}

    if config.AWS_ACCESS_KEY_ID and config.AWS_SECRET_ACCESS_KEY:
        client_config["aws_access_key_id"] = config.AWS_ACCESS_KEY_ID
        client_config["aws_secret_access_key"] = config.AWS_SECRET_ACCESS_KEY

    return client_config


def get_sqs_client(config=settings):
    return boto3.client("sqs", **_get_client_config(config=config))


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
