from unittest.mock import Mock

from app.db import dynamo


def test_get_dynamodb_client_uses_low_level_boto3_client(monkeypatch):
    fake_client = object()
    client_factory = Mock(return_value=fake_client)
    resource_factory = Mock()

    monkeypatch.setattr(dynamo.boto3, "client", client_factory)
    monkeypatch.setattr(dynamo.boto3, "resource", resource_factory)

    client = dynamo.get_dynamodb_client()

    assert client is fake_client
    client_factory.assert_called_once()
    resource_factory.assert_not_called()
