import os
import sys

import boto3

# Add project root to path for imports
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from app.config import settings


def get_dynamodb_resource():
    """Creates DynamoDB resource with configurable endpoint."""
    config = {"region_name": settings.AWS_REGION}

    # For LocalStack or local DynamoDB
    if settings.DYNAMODB_ENDPOINT_URL:
        config["endpoint_url"] = settings.DYNAMODB_ENDPOINT_URL

    # Use explicit credentials if provided
    if settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
        config["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
        config["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY

    return boto3.resource("dynamodb", **config)


def create_incident_table():
    dynamodb = get_dynamodb_resource()
    table_name = settings.DYNAMODB_TABLE_NAME

    print(f"Creating table {table_name}...")
    print(f"  Region: {settings.AWS_REGION}")
    if settings.DYNAMODB_ENDPOINT_URL:
        print(f"  Endpoint: {settings.DYNAMODB_ENDPOINT_URL}")

    try:
        table = dynamodb.create_table(
            TableName=table_name,
            KeySchema=[
                {
                    "AttributeName": "incident_id",
                    "KeyType": "HASH",  # Partition key
                }
            ],
            AttributeDefinitions=[
                {"AttributeName": "incident_id", "AttributeType": "S"},
                {"AttributeName": "status", "AttributeType": "S"},
                {"AttributeName": "created_at", "AttributeType": "S"},
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": "StatusIndex",
                    "KeySchema": [
                        {"AttributeName": "status", "KeyType": "HASH"},
                        {"AttributeName": "created_at", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                    "ProvisionedThroughput": {"ReadCapacityUnits": 5, "WriteCapacityUnits": 5},
                }
            ],
            ProvisionedThroughput={"ReadCapacityUnits": 5, "WriteCapacityUnits": 5},
        )

        # Wait until the table exists.
        table.meta.client.get_waiter("table_exists").wait(TableName=table_name)
        print(f"Table {table_name} created successfully!")
        print(f"Table Status: {table.table_status}")

    except dynamodb.meta.client.exceptions.ResourceInUseException:
        print(f"Table {table_name} already exists.")
    except Exception as e:
        print(f"Error creating table: {e}")


def create_incident_steps_table():
    dynamodb = get_dynamodb_resource()
    table_name = settings.INCIDENT_STEPS_TABLE_NAME

    print(f"Creating table {table_name}...")
    print(f"  Region: {settings.AWS_REGION}")
    if settings.DYNAMODB_ENDPOINT_URL:
        print(f"  Endpoint: {settings.DYNAMODB_ENDPOINT_URL}")

    try:
        table = dynamodb.create_table(
            TableName=table_name,
            KeySchema=[
                {
                    "AttributeName": "step_id",
                    "KeyType": "HASH",
                }
            ],
            AttributeDefinitions=[
                {"AttributeName": "step_id", "AttributeType": "S"},
            ],
            ProvisionedThroughput={"ReadCapacityUnits": 5, "WriteCapacityUnits": 5},
        )

        table.meta.client.get_waiter("table_exists").wait(TableName=table_name)
        print(f"Table {table_name} created successfully!")
        print(f"Table Status: {table.table_status}")

    except dynamodb.meta.client.exceptions.ResourceInUseException:
        print(f"Table {table_name} already exists.")
    except Exception as e:
        print(f"Error creating table: {e}")


def create_incident_step_attempts_table():
    dynamodb = get_dynamodb_resource()
    table_name = settings.INCIDENT_STEP_ATTEMPTS_TABLE_NAME

    print(f"Creating table {table_name}...")
    print(f"  Region: {settings.AWS_REGION}")
    if settings.DYNAMODB_ENDPOINT_URL:
        print(f"  Endpoint: {settings.DYNAMODB_ENDPOINT_URL}")

    try:
        table = dynamodb.create_table(
            TableName=table_name,
            KeySchema=[
                {
                    "AttributeName": "step_id",
                    "KeyType": "HASH",
                },
                {
                    "AttributeName": "attempt",
                    "KeyType": "RANGE",
                },
            ],
            AttributeDefinitions=[
                {"AttributeName": "step_id", "AttributeType": "S"},
                {"AttributeName": "attempt", "AttributeType": "N"},
            ],
            ProvisionedThroughput={"ReadCapacityUnits": 5, "WriteCapacityUnits": 5},
        )

        table.meta.client.get_waiter("table_exists").wait(TableName=table_name)
        print(f"Table {table_name} created successfully!")
        print(f"Table Status: {table.table_status}")

    except dynamodb.meta.client.exceptions.ResourceInUseException:
        print(f"Table {table_name} already exists.")
    except Exception as e:
        print(f"Error creating table: {e}")


def create_users_table():
    dynamodb = get_dynamodb_resource()
    table_name = settings.USERS_TABLE_NAME

    print(f"Creating table {table_name}...")
    print(f"  Region: {settings.AWS_REGION}")
    if settings.DYNAMODB_ENDPOINT_URL:
        print(f"  Endpoint: {settings.DYNAMODB_ENDPOINT_URL}")

    try:
        table = dynamodb.create_table(
            TableName=table_name,
            KeySchema=[
                {
                    "AttributeName": "user_id",
                    "KeyType": "HASH",
                }
            ],
            AttributeDefinitions=[
                {"AttributeName": "user_id", "AttributeType": "S"},
            ],
            ProvisionedThroughput={"ReadCapacityUnits": 5, "WriteCapacityUnits": 5},
        )

        table.meta.client.get_waiter("table_exists").wait(TableName=table_name)
        print(f"Table {table_name} created successfully!")
        print(f"Table Status: {table.table_status}")

    except dynamodb.meta.client.exceptions.ResourceInUseException:
        print(f"Table {table_name} already exists.")
    except Exception as e:
        print(f"Error creating table: {e}")


if __name__ == "__main__":
    create_incident_table()
    create_incident_steps_table()
    create_incident_step_attempts_table()
    create_users_table()
