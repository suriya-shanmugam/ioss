from unittest.mock import Mock

from ioss_common.workflow import AgentResultStatus, AnalyzeResultPayload, IncidentStatus

from app.models import IncidentStepAttempt, IncidentStepState
from app.repositories import incident_step_attempts as attempt_repo


def test_create_incident_step_attempt_writes_expected_item(monkeypatch):
    table = Mock()
    monkeypatch.setattr(
        attempt_repo,
        "get_incident_step_attempts_table",
        Mock(return_value=table),
    )

    attempt_repo.create_incident_step_attempt(
        step_id="step-123",
        attempt=1,
        incident_id="inc-123",
        dispatch_id="dispatch-123",
        workflow_status=IncidentStatus.ANALYZING.value,
        step_state=IncidentStepState.QUEUED,
        input_payload={"status": "analyzing", "alert": {"receiver": "grafana"}},
    )

    table.put_item.assert_called_once()
    item = table.put_item.call_args.kwargs["Item"]
    assert item["step_id"] == "step-123"
    assert item["attempt"] == 1
    assert item["dispatch_id"] == "dispatch-123"
    assert item["workflow_status"] == IncidentStatus.ANALYZING.value
    assert item["step_state"] == IncidentStepState.QUEUED.value


def test_get_incident_step_attempt_returns_item(monkeypatch):
    table = Mock()
    table.get_item.return_value = {
        "Item": {
            "step_id": "step-123",
            "attempt": 1,
            "incident_id": "inc-123",
            "dispatch_id": "dispatch-123",
            "workflow_status": "analyzing",
            "step_state": "completed",
            "result_status": "completed",
            "input_payload": {"status": "analyzing", "alert": {"receiver": "grafana"}},
            "result_payload": {"summary": "done", "decision": "resolve"},
            "error_payload": None,
            "worker_id": "worker-1",
            "claimed_until": None,
            "started_at": "2026-04-03T18:00:01Z",
            "finished_at": "2026-04-03T18:00:10Z",
            "created_at": "2026-04-03T18:00:00Z",
            "updated_at": "2026-04-03T18:00:10Z",
        }
    }
    monkeypatch.setattr(
        attempt_repo,
        "get_incident_step_attempts_table",
        Mock(return_value=table),
    )

    attempt = attempt_repo.get_incident_step_attempt("step-123", 1)

    assert attempt == IncidentStepAttempt(
        step_id="step-123",
        attempt=1,
        incident_id="inc-123",
        dispatch_id="dispatch-123",
        workflow_status=IncidentStatus.ANALYZING,
        step_state=IncidentStepState.COMPLETED,
        result_status=AgentResultStatus.COMPLETED,
        input_payload={"status": "analyzing", "alert": {"receiver": "grafana"}},
        result_payload={"summary": "done", "decision": "resolve"},
        error_payload=None,
        worker_id="worker-1",
        claimed_until=None,
        started_at="2026-04-03T18:00:01Z",
        finished_at="2026-04-03T18:00:10Z",
        created_at="2026-04-03T18:00:00Z",
        updated_at="2026-04-03T18:00:10Z",
    )


def test_list_incident_step_attempts_returns_sorted_attempts(monkeypatch):
    table = Mock()
    table.query.return_value = {
        "Items": [
            {
                "step_id": "step-123",
                "attempt": 1,
                "incident_id": "inc-123",
                "dispatch_id": "dispatch-1",
                "workflow_status": "analyzing",
                "step_state": "failed",
                "result_status": "failed",
                "input_payload": {"status": "analyzing", "alert": {"receiver": "grafana"}},
                "result_payload": None,
                "error_payload": {"message": "boom", "retryable": True},
                "created_at": "2026-04-03T18:00:00Z",
                "updated_at": "2026-04-03T18:00:05Z",
            },
            {
                "step_id": "step-123",
                "attempt": 2,
                "incident_id": "inc-123",
                "dispatch_id": "dispatch-2",
                "workflow_status": "analyzing",
                "step_state": "completed",
                "result_status": "completed",
                "input_payload": {"status": "analyzing", "alert": {"receiver": "grafana"}},
                "result_payload": {"summary": "done", "decision": "resolve"},
                "error_payload": None,
                "created_at": "2026-04-03T18:01:00Z",
                "updated_at": "2026-04-03T18:01:10Z",
            },
        ]
    }
    monkeypatch.setattr(
        attempt_repo,
        "get_incident_step_attempts_table",
        Mock(return_value=table),
    )

    attempts = attempt_repo.list_incident_step_attempts("step-123")

    assert [attempt.attempt for attempt in attempts] == [1, 2]


def test_list_incident_step_attempts_for_incident_uses_incident_index(monkeypatch):
    table = Mock()
    table.query.return_value = {
        "Items": [
            {
                "step_id": "step-123",
                "attempt": 1,
                "incident_id": "inc-123",
                "dispatch_id": "dispatch-1",
                "workflow_status": "analyzing",
                "step_state": "queued",
                "input_payload": {"status": "analyzing", "alert": {"receiver": "grafana"}},
                "created_at": "2026-04-03T18:00:00Z",
                "updated_at": "2026-04-03T18:00:05Z",
            }
        ]
    }
    monkeypatch.setattr(
        attempt_repo,
        "get_incident_step_attempts_table",
        Mock(return_value=table),
    )

    attempts = attempt_repo.list_incident_step_attempts_for_incident("inc-123")

    assert len(attempts) == 1
    table.query.assert_called_once()
    assert table.query.call_args.kwargs["IndexName"] == "IncidentIdIndex"


def test_get_incident_step_attempt_defaults_missing_trace_context(monkeypatch):
    table = Mock()
    table.get_item.return_value = {
        "Item": {
            "step_id": "step-123",
            "attempt": 1,
            "incident_id": "inc-123",
            "dispatch_id": "dispatch-123",
            "workflow_status": "analyzing",
            "step_state": "queued",
            "input_payload": {"status": "analyzing", "alert": {"receiver": "grafana"}},
            "created_at": "2026-04-03T18:00:00Z",
            "updated_at": "2026-04-03T18:00:05Z",
        }
    }
    monkeypatch.setattr(
        attempt_repo,
        "get_incident_step_attempts_table",
        Mock(return_value=table),
    )

    attempt = attempt_repo.get_incident_step_attempt("step-123", 1)

    assert attempt is not None
    assert attempt.trace_context == {}


def test_update_incident_step_attempt_updates_expected_fields(monkeypatch):
    table = Mock()
    monkeypatch.setattr(
        attempt_repo,
        "get_incident_step_attempts_table",
        Mock(return_value=table),
    )

    attempt_repo.update_incident_step_attempt(
        "step-123",
        2,
        step_state=IncidentStepState.COMPLETED,
        result_status=AgentResultStatus.COMPLETED.value,
        result_payload={"summary": "done", "decision": "resolve"},
        finished_at="2026-04-03T18:01:10Z",
    )

    kwargs = table.update_item.call_args.kwargs
    assert kwargs["Key"] == {"step_id": "step-123", "attempt": 2}
    assert kwargs["ExpressionAttributeValues"][":step_state"] == IncidentStepState.COMPLETED.value
    assert (
        kwargs["ExpressionAttributeValues"][":result_status"] == AgentResultStatus.COMPLETED.value
    )


def test_put_incident_step_attempt_item_accepts_typed_model(monkeypatch):
    table = Mock()
    monkeypatch.setattr(
        attempt_repo,
        "get_incident_step_attempts_table",
        Mock(return_value=table),
    )

    attempt_repo.put_incident_step_attempt_item(
        IncidentStepAttempt(
            step_id="step-123",
            attempt=1,
            incident_id="inc-123",
            dispatch_id="dispatch-123",
            workflow_status=IncidentStatus.ANALYZING,
            step_state=IncidentStepState.QUEUED,
            input_payload={"status": "analyzing", "alert": {"receiver": "grafana"}},
            created_at="2026-04-03T18:00:00Z",
        )
    )

    table.put_item.assert_called_once()
    item = table.put_item.call_args.kwargs["Item"]
    assert item["step_id"] == "step-123"
    assert item["attempt"] == 1
    assert item["step_state"] == IncidentStepState.QUEUED.value


def test_update_incident_step_attempt_serializes_typed_result_payload(monkeypatch):
    table = Mock()
    monkeypatch.setattr(
        attempt_repo,
        "get_incident_step_attempts_table",
        Mock(return_value=table),
    )

    attempt_repo.update_incident_step_attempt(
        "step-123",
        2,
        result_payload=AnalyzeResultPayload(summary="done", decision="resolve"),
    )

    values = table.update_item.call_args.kwargs["ExpressionAttributeValues"]
    assert values[":result_payload"] == {"summary": "done", "decision": "resolve"}
