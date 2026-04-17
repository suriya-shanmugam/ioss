from unittest.mock import Mock

from botocore.exceptions import ClientError
from ioss_common.workflow import IncidentStatus

from app.models import IncidentStep, IncidentStepState, IncidentWorkflowUpdate
from app.repositories import workflow_transaction_repository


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
    publish_event = Mock()
    monkeypatch.setattr(workflow_transaction_repository, "_transact_write_items", transact)
    monkeypatch.setattr(workflow_transaction_repository, "_now_iso", Mock(return_value="now"))
    monkeypatch.setattr(workflow_transaction_repository, "inject", Mock())
    monkeypatch.setattr(workflow_transaction_repository, "publish_event", publish_event)

    updated = workflow_transaction_repository.mark_step_and_attempt_dispatched(
        _step(),
        incident_id="inc-123",
        workflow_status="analyzing",
        attempt=1,
        dispatch_id="dispatch-123",
        claimed_until="lease-123",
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
    put_item = items[1]["Put"]["Item"]
    assert "trace_context" in put_item
    publish_event.assert_called_once()
    assert publish_event.call_args.args[0].event_type == "incident.updated"
    assert publish_event.call_args.args[0].incident_id == "inc-123"


def test_build_mark_step_and_attempt_completed_transact_items(monkeypatch):
    monkeypatch.setattr(workflow_transaction_repository, "_now_iso", Mock(return_value="now"))

    items = workflow_transaction_repository._build_mark_step_and_attempt_completed_transact_items(
        "step-123",
        attempt=1,
        dispatch_id="dispatch-123",
        result_payload={"summary": "done", "decision": "resolve"},
        result_status="completed",
    )

    assert len(items) == 2
    assert items[0]["Update"]["TableName"] == "IncidentSteps"
    assert items[1]["Update"]["TableName"] == "IncidentStepAttempts"


def test_complete_step_and_queue_followup_writes_transaction(monkeypatch):
    transact = Mock(return_value=True)
    publish_event = Mock()
    monkeypatch.setattr(workflow_transaction_repository, "_transact_write_items", transact)
    monkeypatch.setattr(workflow_transaction_repository, "_now_iso", Mock(return_value="now"))
    monkeypatch.setattr(workflow_transaction_repository, "publish_event", publish_event)

    result = workflow_transaction_repository.complete_step_and_queue_followup(
        incident_id="inc-123",
        current_status=IncidentStatus.EXECUTING,
        step_id="step-123",
        attempt=1,
        dispatch_id="dispatch-123",
        result_payload={"summary": "done", "decision": "verify"},
        result_status="completed",
        next_step_id="step-456",
        next_status=IncidentStatus.VERIFYING,
        next_input_payload={"status": "verifying", "execution": {"summary": "done"}},
        incident_updates=IncidentWorkflowUpdate(
            updated_at="now",
            status=IncidentStatus.VERIFYING,
        ),
    )

    assert result is not None
    assert result.step_id == "step-456"
    assert result.dispatch_id.startswith("dispatch-")
    items = transact.call_args.args[0]
    assert len(items) == 5
    assert items[0]["Update"]["TableName"] == "IncidentSteps"
    assert items[1]["Update"]["TableName"] == "IncidentStepAttempts"
    assert items[2]["Put"]["TableName"] == "IncidentSteps"
    assert items[3]["Put"]["TableName"] == "IncidentStepAttempts"
    assert items[4]["Update"]["TableName"] == "Incidents"
    publish_event.assert_called_once()
    assert publish_event.call_args.args[0].incident_id == "inc-123"
    next_step_item = items[2]["Put"]["Item"]
    assert next_step_item["max_attempts"]["N"] == "1"


def test_approve_remediation_and_start_execution_writes_transaction(monkeypatch):
    transact = Mock(return_value=True)
    publish_event = Mock()
    monkeypatch.setattr(workflow_transaction_repository, "_transact_write_items", transact)
    monkeypatch.setattr(workflow_transaction_repository, "publish_event", publish_event)

    updated = workflow_transaction_repository.approve_remediation_and_start_execution(
        incident_id="inc-123",
        plan_step_id="step-plan",
        actor="operator@example.com",
        acted_at="2026-04-03T18:01:00Z",
        execution_step_id="step-exec",
        execution_input_payload={"status": "executing", "analysis": {"summary": "approved"}},
        incident_updates=IncidentWorkflowUpdate(
            updated_at="2026-04-03T18:01:00Z",
            status=IncidentStatus.EXECUTING,
        ),
    )

    assert updated is not None
    assert updated.step_id == "step-exec"
    assert updated.dispatch_id.startswith("dispatch-")
    items = transact.call_args.args[0]
    assert len(items) == 4
    assert items[0]["Put"]["TableName"] == "IncidentSteps"
    assert items[1]["Put"]["TableName"] == "IncidentSteps"
    assert items[2]["Put"]["TableName"] == "IncidentStepAttempts"
    assert items[3]["Update"]["TableName"] == "Incidents"
    publish_event.assert_called_once()
    assert publish_event.call_args.args[0].incident_id == "inc-123"


def test_mark_step_and_attempt_in_progress_publishes_incident_updated_event(monkeypatch):
    transact = Mock(return_value=True)
    publish_event = Mock()
    monkeypatch.setattr(workflow_transaction_repository, "_transact_write_items", transact)
    monkeypatch.setattr(workflow_transaction_repository, "_now_iso", Mock(return_value="now"))
    monkeypatch.setattr(workflow_transaction_repository, "publish_event", publish_event)

    updated = workflow_transaction_repository.mark_step_and_attempt_in_progress(
        "step-123",
        incident_id="inc-123",
        attempt=1,
        dispatch_id="dispatch-123",
    )

    assert updated is True
    publish_event.assert_called_once()
    assert publish_event.call_args.args[0].event_type == "incident.updated"
    assert publish_event.call_args.args[0].incident_id == "inc-123"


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
        workflow_transaction_repository, "get_dynamodb_client", Mock(return_value=client)
    )

    result = workflow_transaction_repository._transact_write_items([{"Update": {}}])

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
        workflow_transaction_repository, "get_dynamodb_client", Mock(return_value=client)
    )
    logger = Mock()
    monkeypatch.setattr(workflow_transaction_repository, "logger", logger)

    try:
        workflow_transaction_repository._transact_write_items([{"Update": {}}])
    except ClientError as exc:
        assert exc.response["Error"]["Code"] == "TransactionCanceledException"
    else:
        raise AssertionError("Expected ClientError to be raised")
    logger.exception.assert_called_once()
    assert logger.error.call_count == 2
