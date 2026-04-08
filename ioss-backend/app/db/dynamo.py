import boto3

from app.config import settings


def _dynamodb_config() -> dict:
    config = {"region_name": settings.AWS_REGION}

    # For LocalStack or local DynamoDB
    if settings.DYNAMODB_ENDPOINT_URL:
        config["endpoint_url"] = settings.DYNAMODB_ENDPOINT_URL

    # Use explicit credentials if provided (for local dev)
    if settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
        config["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
        config["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY

    return config


def get_dynamodb_resource():
    """
    Creates DynamoDB resource with configurable endpoint.
    Supports LocalStack for local development.
    """
    return boto3.resource("dynamodb", **_dynamodb_config())


def get_dynamodb_client():
    return boto3.client("dynamodb", **_dynamodb_config())


def get_incidents_table():
    return get_dynamodb_resource().Table(settings.DYNAMODB_TABLE_NAME)


def get_incident_steps_table():
    return get_dynamodb_resource().Table(settings.INCIDENT_STEPS_TABLE_NAME)


def get_incident_step_attempts_table():
    return get_dynamodb_resource().Table(settings.INCIDENT_STEP_ATTEMPTS_TABLE_NAME)


def get_users_table():
    return get_dynamodb_resource().Table(settings.USERS_TABLE_NAME)


def get_teams_table():
    return get_dynamodb_resource().Table(settings.TEAMS_TABLE_NAME)


def get_team_memberships_table():
    return get_dynamodb_resource().Table(settings.TEAM_MEMBERSHIPS_TABLE_NAME)


def get_grafana_alert_catalog_table():
    return get_dynamodb_resource().Table(settings.GRAFANA_ALERT_CATALOG_TABLE_NAME)


def get_alert_ownerships_table():
    return get_dynamodb_resource().Table(settings.ALERT_OWNERSHIPS_TABLE_NAME)
