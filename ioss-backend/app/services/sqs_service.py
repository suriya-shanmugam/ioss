import boto3

from app.config import settings


def get_sqs_client_config(config=settings) -> dict:
    client_config = {"region_name": config.AWS_REGION}

    if config.AWS_ACCESS_KEY_ID and config.AWS_SECRET_ACCESS_KEY:
        client_config["aws_access_key_id"] = config.AWS_ACCESS_KEY_ID
        client_config["aws_secret_access_key"] = config.AWS_SECRET_ACCESS_KEY

    return client_config


def get_sqs_client(config=settings):
    return boto3.client("sqs", **get_sqs_client_config(config=config))
