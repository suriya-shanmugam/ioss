import boto3


def _config_attr(config, *names, default=None):
    for name in names:
        if hasattr(config, name):
            value = getattr(config, name)
            if value is not None:
                return value
    return default


def get_sqs_client_config(config) -> dict:
    client_config = {
        "region_name": _config_attr(config, "AWS_REGION", "aws_region"),
    }

    access_key_id = _config_attr(config, "AWS_ACCESS_KEY_ID", "aws_access_key_id")
    secret_access_key = _config_attr(config, "AWS_SECRET_ACCESS_KEY", "aws_secret_access_key")
    if access_key_id and secret_access_key:
        client_config["aws_access_key_id"] = access_key_id
        client_config["aws_secret_access_key"] = secret_access_key

    return client_config


def get_sqs_client(config):
    return boto3.client("sqs", **get_sqs_client_config(config))
