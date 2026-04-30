from unittest.mock import Mock

from ioss_common.workflow import AnalyzeResultPayload

from app.models import IncidentStep, IncidentStepState
from app.repositories import incident_steps as step_repo


def test_create_incident_step_writes_expected_item(monkeypatch):
    table = Mock()
    monkeypatch.setattr(step_repo, "get_incident_steps_table", Mock(return_value=table))
    monkeypatch.setattr(step_repo.uuid, "uuid4", Mock(return_value="abcd1234efgh5678"))

    step_id = step_repo.create_incident_step(
        "inc-123",
        input_payload={"status": "analyzing"},
        max_attempts=5,
    )

    assert step_id == "step-abcd1234"
    table.put_item.assert_called_once()
    item = table.put_item.call_args.kwargs["Item"]
    assert item["incident_id"] == "inc-123"
    assert item["state"] == IncidentStepState.PENDING.value
    assert item["attempt"] == 1
    assert item["max_attempts"] == 5
    assert item["input_payload"] == {"status": "analyzing"}
    assert item["dispatch_id"] is None


def test_create_incident_step_uses_configured_default_max_attempts(monkeypatch):
    table = Mock()
    monkeypatch.setattr(step_repo, "get_incident_steps_table", Mock(return_value=table))
    monkeypatch.setattr(step_repo.uuid, "uuid4", Mock(return_value="abcd1234efgh5678"))

    step_repo.create_incident_step(
        "inc-123",
        input_payload={"status": "analyzing"},
    )

    item = table.put_item.call_args.kwargs["Item"]
    assert item["max_attempts"] == 1


def test_get_incident_step_returns_item(monkeypatch):
    table = Mock()
    table.get_item.return_value = {
        "Item": {
            "step_id": "step-123",
            "incident_id": "inc-123",
            "state": "queued",
            "attempt": 1,
            "max_attempts": 3,
            "next_run_at": None,
            "input_payload": {"status": "analyzing", "alert": {"receiver": "grafana"}},
            "result_payload": None,
            "error_payload": None,
            "claimed_until": None,
            "dispatch_id": None,
            "created_at": "2026-04-03T18:00:00Z",
            "updated_at": "2026-04-03T18:00:00Z",
        }
    }
    monkeypatch.setattr(step_repo, "get_incident_steps_table", Mock(return_value=table))

    assert step_repo.get_incident_step("step-123") == IncidentStep(
        step_id="step-123",
        incident_id="inc-123",
        state=IncidentStepState.QUEUED,
        attempt=1,
        max_attempts=3,
        next_run_at=None,
        input_payload={"status": "analyzing", "alert": {"receiver": "grafana"}},
        result_payload=None,
        error_payload=None,
        claimed_until=None,
        dispatch_id=None,
        created_at="2026-04-03T18:00:00Z",
        updated_at="2026-04-03T18:00:00Z",
    )


def test_put_incident_step_item_accepts_typed_model(monkeypatch):
    table = Mock()
    monkeypatch.setattr(step_repo, "get_incident_steps_table", Mock(return_value=table))

    step_repo.put_incident_step_item(
        IncidentStep(
            step_id="step-123",
            incident_id="inc-123",
            state=IncidentStepState.QUEUED,
            attempt=1,
            max_attempts=3,
            input_payload={"status": "analyzing", "alert": {"receiver": "grafana"}},
            created_at="2026-04-03T18:00:00Z",
        )
    )

    table.put_item.assert_called_once()
    item = table.put_item.call_args.kwargs["Item"]
    assert item["step_id"] == "step-123"
    assert item["state"] == IncidentStepState.QUEUED.value


def test_update_incident_step_serializes_typed_result_payload(monkeypatch):
    table = Mock()
    monkeypatch.setattr(step_repo, "get_incident_steps_table", Mock(return_value=table))

    step_repo.update_incident_step(
        "step-123",
        result_payload=AnalyzeResultPayload(summary="done", decision="resolve"),
    )

    table.update_item.assert_called_once()
    values = table.update_item.call_args.kwargs["ExpressionAttributeValues"]
    assert values[":result_payload"] == {"summary": "done", "decision": "resolve"}


def test_list_incident_steps_returns_sorted_steps(monkeypatch):
    table = Mock()
    table.query.return_value = {
        "Items": [
            {
                "step_id": "step-2",
                "incident_id": "inc-123",
                "state": "completed",
                "attempt": 1,
                "max_attempts": 3,
                "next_run_at": None,
                "input_payload": {"status": "analyzing", "alert": {"receiver": "grafana"}},
                "result_payload": None,
                "error_payload": None,
                "claimed_until": None,
                "dispatch_id": None,
                "created_at": "2026-04-03T18:05:00Z",
                "updated_at": "2026-04-03T18:05:00Z",
            },
            {
                "step_id": "step-1",
                "incident_id": "inc-123",
                "state": "queued",
                "attempt": 1,
                "max_attempts": 3,
                "next_run_at": None,
                "input_payload": {"status": "analyzing", "alert": {"receiver": "grafana"}},
                "result_payload": None,
                "error_payload": None,
                "claimed_until": None,
                "dispatch_id": None,
                "created_at": "2026-04-03T18:00:00Z",
                "updated_at": "2026-04-03T18:00:00Z",
            },
        ]
    }
    monkeypatch.setattr(step_repo, "get_incident_steps_table", Mock(return_value=table))

    steps = step_repo.list_incident_steps("inc-123")

    assert [step.step_id for step in steps] == ["step-1", "step-2"]
    table.query.assert_called_once()
    assert table.query.call_args.kwargs["IndexName"] == "IncidentIdIndex"
    table.scan.assert_not_called()


def test_build_incident_step_item_omits_max_attempts_for_non_runnable_step():
    item = step_repo.build_incident_step_item(
        "inc-123",
        step_id="step-123",
        kind="escalation",
        payload={"approved": True},
    )

    assert item["attempt"] is None
    assert item["max_attempts"] is None
