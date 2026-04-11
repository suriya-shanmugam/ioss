from unittest.mock import Mock

from app.services import notification_queue_service


def test_enqueue_incident_notification_skips_when_all_channels_disabled(stub_config, monkeypatch):
    stub_config.EMAIL_NOTIFICATIONS_ENABLED = False
    stub_config.SLACK_NOTIFICATIONS_ENABLED = False
    get_client = Mock()
    monkeypatch.setattr(notification_queue_service, "get_sqs_client", get_client)

    notification_queue_service.enqueue_incident_notification("inc-123", config=stub_config)

    get_client.assert_not_called()


def test_enqueue_incident_notification_skips_without_queue_url(stub_config, monkeypatch):
    stub_config.SQS_NOTIFICATION_QUEUE_URL = ""
    get_client = Mock()
    monkeypatch.setattr(notification_queue_service, "get_sqs_client", get_client)

    notification_queue_service.enqueue_incident_notification("inc-123", config=stub_config)

    get_client.assert_not_called()


def test_enqueue_incident_notification_sends_message_when_slack_only_enabled(
    stub_config, monkeypatch
):
    stub_config.EMAIL_NOTIFICATIONS_ENABLED = False
    stub_config.SLACK_NOTIFICATIONS_ENABLED = True
    sqs_client = Mock()
    monkeypatch.setattr(notification_queue_service, "get_sqs_client", Mock(return_value=sqs_client))

    notification_queue_service.enqueue_incident_notification("inc-123", config=stub_config)

    sqs_client.send_message.assert_called_once()
    kwargs = sqs_client.send_message.call_args.kwargs
    assert kwargs["QueueUrl"] == "https://sqs.example.com/queue"
    assert kwargs["DelaySeconds"] == 60
    assert kwargs["MessageBody"] == '{"incident_id": "inc-123"}'
