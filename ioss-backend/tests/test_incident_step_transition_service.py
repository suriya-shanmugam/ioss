from unittest.mock import Mock

from botocore.exceptions import ClientError
from ioss_common.workflow import IncidentStatus

from app.models.schemas import IncidentStep, IncidentStepState
from app.services import incident_step_transition_service


def _step() -> IncidentStep:
    return IncidentStep(
        step_id="step-123",
        incident_id="inc-123",
        state=IncidentStepState.PENDING,
        attempt=1,
        max_attempts=3,
        input_payload={"status": IncidentStatus.ANALYZING.value, "alert": {"receiver": "grafana"}},
        created_at="2026-04-03T18:00:00Z",
    )


def test_mark_step_and_attempt_dispatched_writes_transaction(monkeypatch):
    transact = Mock(return_value=True)
    monkeypatch.setattr(incident_step_transition_service, "_transact_write_items", transact)
    monkeypatch.setattr(incident_step_transition_service, "_now_iso", Mock(return_value="now"))

    updated = incident_step_transition_service.mark_step_and_attempt_dispatched(
        _step(),
        incident_id="inc-123",
        workflow_status="analyzing",
        attempt=1,
        dispatch_id="dispatch-123",
        claimed_until="lease-123",
        worker_message_id="msg-123",
        expected_states=(IncidentStepState.PENDING,),
    )

    assert updated is True
    transact.assert_called_once()
    items = transact.call_args.args[0]
    assert len(items) == 2
    assert items[0]["Update"]["TableName"] == "IncidentSteps"
    assert (
        items[0]["Update"]["ConditionExpression"]
        == "#attempt = :attempt AND (#state = :expected_state_0)"
    )
    assert items[1]["Put"]["TableName"] == "IncidentStepAttempts"


def test_mark_step_and_attempt_completed_writes_transaction(monkeypatch):
    transact = Mock(return_value=True)
    monkeypatch.setattr(incident_step_transition_service, "_transact_write_items", transact)
    monkeypatch.setattr(incident_step_transition_service, "_now_iso", Mock(return_value="now"))

    updated = incident_step_transition_service.mark_step_and_attempt_completed(
        "step-123",
        attempt=1,
        dispatch_id="dispatch-123",
        result_payload={"summary": "done", "decision": "resolve"},
        result_status="completed",
    )

    assert updated is True
    items = transact.call_args.args[0]
    assert len(items) == 2
    assert items[0]["Update"]["TableName"] == "IncidentSteps"
    assert items[1]["Update"]["TableName"] == "IncidentStepAttempts"


def test_transact_write_items_returns_false_for_conditional_cancellation(monkeypatch):
    client = Mock()
    client.transact_write_items.side_effect = ClientError(
        {
            "Error": {"Code": "TransactionCanceledException", "Message": "cancelled"},
            "CancellationReasons": [
                {"Code": "ConditionalCheckFailed"},
                {"Code": "None"},
            ],
        },
        "TransactWriteItems",
    )
    monkeypatch.setattr(
        incident_step_transition_service, "get_dynamodb_client", Mock(return_value=client)
    )

    result = incident_step_transition_service._transact_write_items([{"Update": {}}])

    assert result is False


def test_transact_write_items_raises_for_nonconditional_transaction_failure(monkeypatch):
    client = Mock()
    client.transact_write_items.side_effect = ClientError(
        {
            "Error": {"Code": "TransactionCanceledException", "Message": "cancelled"},
            "CancellationReasons": [
                {"Code": "ProvisionedThroughputExceeded"},
            ],
        },
        "TransactWriteItems",
    )
    monkeypatch.setattr(
        incident_step_transition_service, "get_dynamodb_client", Mock(return_value=client)
    )
    logger = Mock()
    monkeypatch.setattr(incident_step_transition_service, "logger", logger)

    try:
        incident_step_transition_service._transact_write_items([{"Update": {}}])
    except ClientError as exc:
        assert exc.response["Error"]["Code"] == "TransactionCanceledException"
    else:
        raise AssertionError("Expected ClientError to be raised")
    logger.exception.assert_called_once()
    assert logger.error.call_count == 2
