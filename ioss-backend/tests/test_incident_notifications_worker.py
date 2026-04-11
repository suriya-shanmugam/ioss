from unittest.mock import Mock

from app.workers import incident_notifications


def test_process_message_calls_notification_service(stub_config, monkeypatch):
    process_notification = Mock()
    monkeypatch.setattr(
        incident_notifications, "process_incident_notification", process_notification
    )

    incident_notifications._process_message(
        {"Body": '{"incident_id": "inc-123"}'},
        config=stub_config,
    )

    process_notification.assert_called_once()
    assert process_notification.call_args.kwargs["config"] is stub_config


def test_process_available_messages_once_returns_zero_without_messages(stub_config):
    sqs_client = Mock()
    sqs_client.receive_message.return_value = {}

    count = incident_notifications.process_available_messages_once(sqs_client, config=stub_config)

    assert count == 0
    sqs_client.delete_message.assert_not_called()


def test_process_available_messages_once_deletes_message_after_success(stub_config, monkeypatch):
    sqs_client = Mock()
    sqs_client.receive_message.return_value = {
        "Messages": [{"Body": '{"incident_id": "inc-123"}', "ReceiptHandle": "receipt-1"}]
    }
    monkeypatch.setattr(incident_notifications, "_process_message", Mock())

    count = incident_notifications.process_available_messages_once(sqs_client, config=stub_config)

    assert count == 1
    sqs_client.delete_message.assert_called_once_with(
        QueueUrl="https://sqs.example.com/queue",
        ReceiptHandle="receipt-1",
    )


def test_process_available_messages_once_keeps_message_on_failure(stub_config, monkeypatch):
    sqs_client = Mock()
    sqs_client.receive_message.return_value = {
        "Messages": [{"Body": '{"incident_id": "inc-123"}', "ReceiptHandle": "receipt-1"}]
    }
    monkeypatch.setattr(
        incident_notifications, "_process_message", Mock(side_effect=RuntimeError("boom"))
    )

    count = incident_notifications.process_available_messages_once(sqs_client, config=stub_config)

    assert count == 1
    sqs_client.delete_message.assert_not_called()
