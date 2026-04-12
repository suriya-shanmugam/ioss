from unittest.mock import Mock

from app.models import IncidentStep
from app.services import seed_service


def test_seed_incidents_creates_five_incidents_with_steps_and_attempts(monkeypatch):
    put_incidents = Mock()
    put_steps = Mock()
    put_attempts = Mock()
    publish_event = Mock()
    monkeypatch.setattr(seed_service, "put_incident_items", put_incidents)
    monkeypatch.setattr(seed_service, "put_incident_step_items", put_steps)
    monkeypatch.setattr(seed_service, "put_incident_step_attempt_items", put_attempts)
    monkeypatch.setattr(seed_service, "publish_event", publish_event)

    result = seed_service.seed_incidents()

    assert result["created_count"] == 5
    assert len(result["incident_ids"]) == 5
    assert put_incidents.call_count == 5
    assert put_steps.call_count == 5
    assert put_attempts.call_count == 5
    publish_event.assert_called_once()
    assert publish_event.call_args.args[0].event_type == "incidents.seeded"


def test_seed_incidents_only_creates_attempts_for_runnable_step_kinds(monkeypatch):
    put_incidents = Mock()
    put_steps = Mock()
    put_attempts = Mock()
    monkeypatch.setattr(seed_service, "put_incident_items", put_incidents)
    monkeypatch.setattr(seed_service, "put_incident_step_items", put_steps)
    monkeypatch.setattr(seed_service, "put_incident_step_attempt_items", put_attempts)

    seed_service.seed_incidents()

    steps_by_id = {
        step["step_id"]: step for call in put_steps.call_args_list for step in call.args[0]
    }
    runnable_kinds = {"analysis", "execution", "verification"}

    for call in put_attempts.call_args_list:
        for attempt in call.args[0]:
            step = steps_by_id[attempt["step_id"]]
            assert step["kind"] in runnable_kinds


def test_seed_incidents_do_not_create_pending_approval_or_remediation_plan_steps(monkeypatch):
    put_incidents = Mock()
    put_steps = Mock()
    put_attempts = Mock()
    monkeypatch.setattr(seed_service, "put_incident_items", put_incidents)
    monkeypatch.setattr(seed_service, "put_incident_step_items", put_steps)
    monkeypatch.setattr(seed_service, "put_incident_step_attempt_items", put_attempts)

    seed_service.seed_incidents()

    for call in put_incidents.call_args_list:
        for incident in call.args[0]:
            assert incident["status"] != "pending_approval"
            assert incident.get("remediation") is None

    for call in put_steps.call_args_list:
        for step in call.args[0]:
            assert step["kind"] != "remediation_plan"


def test_seeded_steps_are_schema_valid(monkeypatch):
    monkeypatch.setattr(seed_service, "put_incident_items", Mock())
    put_steps = Mock()
    monkeypatch.setattr(seed_service, "put_incident_step_items", put_steps)
    monkeypatch.setattr(seed_service, "put_incident_step_attempt_items", Mock())

    seed_service.seed_incidents()

    for call in put_steps.call_args_list:
        for item in call.args[0]:
            IncidentStep.model_validate(item)


def test_clear_incident_data_deletes_incidents_steps_and_attempts(monkeypatch):
    delete_incidents = Mock()
    delete_steps = Mock()
    delete_attempts = Mock()
    publish_event = Mock()
    monkeypatch.setattr(
        seed_service,
        "scan_all_incidents",
        Mock(return_value=[{"incident_id": "inc-1"}, {"incident_id": "inc-2"}]),
    )
    monkeypatch.setattr(
        seed_service,
        "scan_all_incident_steps",
        Mock(return_value=[{"step_id": "step-1"}]),
    )
    monkeypatch.setattr(
        seed_service,
        "scan_all_incident_step_attempts",
        Mock(return_value=[{"step_id": "step-1", "attempt": 1}]),
    )
    monkeypatch.setattr(seed_service, "delete_incidents", delete_incidents)
    monkeypatch.setattr(seed_service, "delete_incident_steps", delete_steps)
    monkeypatch.setattr(seed_service, "delete_incident_step_attempts", delete_attempts)
    monkeypatch.setattr(seed_service, "publish_event", publish_event)

    result = seed_service.clear_incident_data()

    assert result == {
        "deleted_incidents": 2,
        "deleted_steps": 1,
        "deleted_attempts": 1,
    }
    delete_incidents.assert_called_once_with([{"incident_id": "inc-1"}, {"incident_id": "inc-2"}])
    delete_steps.assert_called_once_with([{"step_id": "step-1"}])
    delete_attempts.assert_called_once_with([{"step_id": "step-1", "attempt": 1}])
    publish_event.assert_called_once()
    assert publish_event.call_args.args[0].event_type == "incidents.cleared"
