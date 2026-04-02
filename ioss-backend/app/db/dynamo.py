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


# Initialize DynamoDB Resource
dynamodb = get_dynamodb_resource()
incidents_table = dynamodb.Table(settings.DYNAMODB_TABLE_NAME)
users_table = dynamodb.Table(settings.USERS_TABLE_NAME)
