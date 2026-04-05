from unittest.mock import Mock

from ioss_common.workflow import AnalyzeAgentResultMessage, IncidentStatus

from app.workers import agent_results


def test_process_message_calls_workflow_service(monkeypatch):
    process_result = Mock()
    monkeypatch.setattr(agent_results, "process_agent_result_message", process_result)

    agent_results._process_message(
        {
            "Body": AnalyzeAgentResultMessage(
                incident_id="inc-123",
                step_id="step-1",
                status=IncidentStatus.ANALYZING,
                attempt=1,
                dispatch_id="dispatch-1",
                result_status="completed",
            ).model_dump_json()
        }
    )

    process_result.assert_called_once()
    assert process_result.call_args.args[0] == AnalyzeAgentResultMessage(
        incident_id="inc-123",
        step_id="step-1",
        status=IncidentStatus.ANALYZING,
        attempt=1,
        dispatch_id="dispatch-1",
        result_status="completed",
    )


def test_process_available_messages_once_consumes_and_deletes(stub_config):
    sqs_client = Mock()
    sqs_client.receive_message.return_value = {
        "Messages": [{"Body": '{"incident_id": "inc-123"}', "ReceiptHandle": "receipt-1"}]
    }

    process_message = Mock(
        return_value=agent_results.AgentResultProcessingResult(
            outcome=agent_results.AgentResultProcessingOutcome.APPLIED
        )
    )
    original = agent_results._process_message_with_details
    agent_results._process_message_with_details = process_message
    try:
        count = agent_results.process_available_messages_once(sqs_client, config=stub_config)
    finally:
        agent_results._process_message_with_details = original

    assert count == 1
    process_message.assert_called_once()
    sqs_client.delete_message.assert_called_once_with(
        QueueUrl="https://sqs.example.com/agent-results",
        ReceiptHandle="receipt-1",
    )


def test_process_available_messages_once_deletes_stale_duplicate(stub_config):
    sqs_client = Mock()
    sqs_client.receive_message.return_value = {
        "Messages": [{"Body": '{"incident_id": "inc-123"}', "ReceiptHandle": "receipt-1"}]
    }

    original = agent_results._process_message_with_details
    agent_results._process_message_with_details = Mock(
        return_value=agent_results.AgentResultProcessingResult(
            outcome=agent_results.AgentResultProcessingOutcome.STALE_DUPLICATE,
            reason="older_attempt message_attempt=1 current_attempt=2",
        )
    )
    try:
        count = agent_results.process_available_messages_once(sqs_client, config=stub_config)
    finally:
        agent_results._process_message_with_details = original

    assert count == 1
    sqs_client.delete_message.assert_called_once_with(
        QueueUrl="https://sqs.example.com/agent-results",
        ReceiptHandle="receipt-1",
    )


def test_process_available_messages_once_deletes_invalid_contract_message(stub_config):
    sqs_client = Mock()
    sqs_client.receive_message.return_value = {
        "Messages": [{"Body": '{"incident_id": "inc-123"}', "ReceiptHandle": "receipt-1"}]
    }

    original = agent_results._process_message_with_details
    agent_results._process_message_with_details = Mock(side_effect=ValueError("bad contract"))
    try:
        count = agent_results.process_available_messages_once(sqs_client, config=stub_config)
    finally:
        agent_results._process_message_with_details = original

    assert count == 1
    sqs_client.delete_message.assert_called_once_with(
        QueueUrl="https://sqs.example.com/agent-results",
        ReceiptHandle="receipt-1",
    )
