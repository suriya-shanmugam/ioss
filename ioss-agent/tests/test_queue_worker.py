import json
import logging
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from ioss_common.workflow import AgentResultStatus, AnalyzeAgentResultMessage, IncidentStatus

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


import queue_worker  # noqa: E402


def _config():
    return SimpleNamespace(
        sqs_agent_work_queue_url="https://sqs.example.com/agent-work",
        sqs_agent_results_queue_url="https://sqs.example.com/agent-results",
        sqs_wait_time_seconds=1,
        sqs_visibility_timeout_seconds=30,
    )


def _work_message_body() -> str:
    return json.dumps(
        {
            "incident_id": "inc-123",
            "step_id": "step-123",
            "status": "analyzing",
            "attempt": 1,
            "dispatch_id": "dispatch-123",
            "input_payload": {
                "status": "analyzing",
                "alert": {"receiver": "grafana"},
            },
        }
    )


def _result_message(result_status: AgentResultStatus = AgentResultStatus.COMPLETED):
    payload = {
        "incident_id": "inc-123",
        "step_id": "step-123",
        "status": IncidentStatus.ANALYZING,
        "attempt": 1,
        "dispatch_id": "dispatch-123",
        "result_status": result_status,
        "worker_id": "worker-1",
        "started_at": "2026-04-04T23:00:00Z",
        "finished_at": "2026-04-04T23:00:01Z",
    }
    if result_status is AgentResultStatus.COMPLETED:
        payload["result_payload"] = {"summary": "done", "decision": "resolve"}
    else:
        payload["error_payload"] = {"message": "boom", "retryable": True}
    return AnalyzeAgentResultMessage(**payload)


def test_process_available_messages_once_logs_and_publishes_result(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    sqs_client = Mock()
    sqs_client.receive_message.return_value = {
        "Messages": [{"Body": _work_message_body(), "ReceiptHandle": "receipt-1"}]
    }
    sqs_client.send_message.return_value = {"MessageId": "result-msg-1"}

    async def _process(_work_message):
        return _result_message()

    monkeypatch.setattr(queue_worker, "process_work_message", _process)

    count = queue_worker.process_available_messages_once(sqs_client, _config())

    assert count == 1
    sqs_client.send_message.assert_called_once()
    sqs_client.delete_message.assert_called_once_with(
        QueueUrl="https://sqs.example.com/agent-work",
        ReceiptHandle="receipt-1",
    )
    assert "Received agent work SQS message" in caplog.text
    assert _work_message_body() in caplog.text
    assert "Publishing agent result" in caplog.text
    assert '"result_status":"completed"' in caplog.text
    assert "Deleted agent work SQS message" in caplog.text


def test_process_available_messages_once_publishes_failed_result_on_processing_exception(
    monkeypatch, caplog
):
    caplog.set_level(logging.INFO)
    sqs_client = Mock()
    sqs_client.receive_message.return_value = {
        "Messages": [{"Body": _work_message_body(), "ReceiptHandle": "receipt-1"}]
    }
    sqs_client.send_message.return_value = {"MessageId": "result-msg-1"}

    async def _process(_work_message):
        raise RuntimeError("pods/exec forbidden")

    monkeypatch.setattr(queue_worker, "process_work_message", _process)

    count = queue_worker.process_available_messages_once(sqs_client, _config())

    assert count == 1
    sqs_client.send_message.assert_called_once()
    sent_body = sqs_client.send_message.call_args.kwargs["MessageBody"]
    sent_message = json.loads(sent_body)
    assert sent_message["result_status"] == "failed"
    assert sent_message["error_payload"]["message"] == "pods/exec forbidden"
    sqs_client.delete_message.assert_called_once_with(
        QueueUrl="https://sqs.example.com/agent-work",
        ReceiptHandle="receipt-1",
    )
    assert "Queue worker failed after parsing work message" in caplog.text
    assert "Built fallback failed agent result" in caplog.text
    assert "Publishing agent result" in caplog.text


def test_process_available_messages_once_deletes_work_message_when_publish_fails(
    monkeypatch, caplog
):
    caplog.set_level(logging.INFO)
    sqs_client = Mock()
    sqs_client.receive_message.return_value = {
        "Messages": [{"Body": _work_message_body(), "ReceiptHandle": "receipt-1"}]
    }
    sqs_client.send_message.side_effect = RuntimeError("sqs down")

    async def _process(_work_message):
        return _result_message()

    monkeypatch.setattr(queue_worker, "process_work_message", _process)

    count = queue_worker.process_available_messages_once(sqs_client, _config())

    assert count == 1
    sqs_client.send_message.assert_called_once()
    sqs_client.delete_message.assert_called_once_with(
        QueueUrl="https://sqs.example.com/agent-work",
        ReceiptHandle="receipt-1",
    )
    assert "Failed to publish agent result" in caplog.text
    assert "Deleted agent work SQS message" in caplog.text


def test_process_available_messages_once_drops_invalid_message_and_deletes(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    sqs_client = Mock()
    sqs_client.receive_message.return_value = {
        "Messages": [{"Body": '{"incident_id":"inc-123"}', "ReceiptHandle": "receipt-1"}]
    }

    process_work_message = Mock()
    monkeypatch.setattr(queue_worker, "process_work_message", process_work_message)

    count = queue_worker.process_available_messages_once(sqs_client, _config())

    assert count == 1
    process_work_message.assert_not_called()
    sqs_client.send_message.assert_not_called()
    sqs_client.delete_message.assert_called_once_with(
        QueueUrl="https://sqs.example.com/agent-work",
        ReceiptHandle="receipt-1",
    )
    assert "Failed to parse or prepare agent work message" in caplog.text
    assert "Dropping invalid agent work message after parse failure" in caplog.text
