import boto3

from app.config import settings


def get_dynamodb_resource():
    """
    Creates DynamoDB resource with configurable endpoint.
    Supports LocalStack for local development.
    """
    config = {"region_name": settings.AWS_REGION}

    # For LocalStack or local DynamoDB
    if settings.DYNAMODB_ENDPOINT_URL:
        config["endpoint_url"] = settings.DYNAMODB_ENDPOINT_URL

    # Use explicit credentials if provided (for local dev)
    if settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
        config["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
        config["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY

    return boto3.resource("dynamodb", **config)


def get_dynamodb_client():
    return get_dynamodb_resource().meta.client


def get_incidents_table():
    return get_dynamodb_resource().Table(settings.DYNAMODB_TABLE_NAME)


def get_incident_steps_table():
    return get_dynamodb_resource().Table(settings.INCIDENT_STEPS_TABLE_NAME)


def get_incident_step_attempts_table():
    return get_dynamodb_resource().Table(settings.INCIDENT_STEP_ATTEMPTS_TABLE_NAME)


def get_users_table():
    return get_dynamodb_resource().Table(settings.USERS_TABLE_NAME)
