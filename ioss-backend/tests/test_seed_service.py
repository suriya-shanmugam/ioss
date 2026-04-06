from unittest.mock import MagicMock, Mock

from app.models.schemas import IncidentStep
from app.services import seed_service


def test_seed_incidents_creates_five_incidents_with_steps_and_attempts(monkeypatch):
    incidents_table = Mock()
    steps_table = Mock()
    attempts_table = Mock()
    monkeypatch.setattr(seed_service, "get_incidents_table", Mock(return_value=incidents_table))
    monkeypatch.setattr(seed_service, "get_incident_steps_table", Mock(return_value=steps_table))
    monkeypatch.setattr(
        seed_service, "get_incident_step_attempts_table", Mock(return_value=attempts_table)
    )

    result = seed_service.seed_incidents()

    assert result["created_count"] == 5
    assert len(result["incident_ids"]) == 5
    assert incidents_table.put_item.call_count == 5
    assert steps_table.put_item.call_count >= 5
    assert attempts_table.put_item.call_count >= 1


def test_seed_incidents_only_creates_attempts_for_runnable_step_kinds(monkeypatch):
    incidents_table = Mock()
    steps_table = Mock()
    attempts_table = Mock()
    monkeypatch.setattr(seed_service, "get_incidents_table", Mock(return_value=incidents_table))
    monkeypatch.setattr(seed_service, "get_incident_steps_table", Mock(return_value=steps_table))
    monkeypatch.setattr(
        seed_service, "get_incident_step_attempts_table", Mock(return_value=attempts_table)
    )

    seed_service.seed_incidents()

    steps_by_id = {
        call.kwargs["Item"]["step_id"]: call.kwargs["Item"]
        for call in steps_table.put_item.call_args_list
    }
    runnable_kinds = {"analysis", "execution", "verification"}

    for call in attempts_table.put_item.call_args_list:
        attempt = call.kwargs["Item"]
        step = steps_by_id[attempt["step_id"]]
        assert step["kind"] in runnable_kinds


def test_seed_incidents_pending_approval_records_reference_remediation_plan(monkeypatch):
    incidents_table = Mock()
    steps_table = Mock()
    attempts_table = Mock()
    monkeypatch.setattr(seed_service, "get_incidents_table", Mock(return_value=incidents_table))
    monkeypatch.setattr(seed_service, "get_incident_steps_table", Mock(return_value=steps_table))
    monkeypatch.setattr(
        seed_service, "get_incident_step_attempts_table", Mock(return_value=attempts_table)
    )

    seed_service.seed_incidents()

    steps_by_incident = {}
    for call in steps_table.put_item.call_args_list:
        step = call.kwargs["Item"]
        steps_by_incident.setdefault(step["incident_id"], []).append(step)

    for call in incidents_table.put_item.call_args_list:
        incident = call.kwargs["Item"]
        remediation = incident.get("remediation")
        if incident["status"] == "pending_approval":
            assert remediation is not None
            matching_step = next(
                step
                for step in steps_by_incident[incident["incident_id"]]
                if step["step_id"] == remediation["plan_step_id"]
            )
            assert matching_step["kind"] == "remediation_plan"


def test_seeded_steps_are_schema_valid(monkeypatch):
    incidents_table = Mock()
    steps_table = Mock()
    attempts_table = Mock()
    monkeypatch.setattr(seed_service, "get_incidents_table", Mock(return_value=incidents_table))
    monkeypatch.setattr(seed_service, "get_incident_steps_table", Mock(return_value=steps_table))
    monkeypatch.setattr(
        seed_service, "get_incident_step_attempts_table", Mock(return_value=attempts_table)
    )

    seed_service.seed_incidents()

    for call in steps_table.put_item.call_args_list:
        IncidentStep.model_validate(call.kwargs["Item"])


def test_clear_incident_data_deletes_incidents_steps_and_attempts(monkeypatch):
    incidents_table = Mock()
    steps_table = Mock()
    attempts_table = Mock()

    incidents_table.scan.return_value = {
        "Items": [{"incident_id": "inc-1"}, {"incident_id": "inc-2"}]
    }
    steps_table.scan.return_value = {"Items": [{"step_id": "step-1"}]}
    attempts_table.scan.return_value = {"Items": [{"step_id": "step-1", "attempt": 1}]}

    incident_batch = Mock()
    step_batch = Mock()
    attempt_batch = Mock()
    incidents_table.batch_writer.return_value = MagicMock()
    steps_table.batch_writer.return_value = MagicMock()
    attempts_table.batch_writer.return_value = MagicMock()
    incidents_table.batch_writer.return_value.__enter__.return_value = incident_batch
    steps_table.batch_writer.return_value.__enter__.return_value = step_batch
    attempts_table.batch_writer.return_value.__enter__.return_value = attempt_batch

    monkeypatch.setattr(seed_service, "get_incidents_table", Mock(return_value=incidents_table))
    monkeypatch.setattr(seed_service, "get_incident_steps_table", Mock(return_value=steps_table))
    monkeypatch.setattr(
        seed_service, "get_incident_step_attempts_table", Mock(return_value=attempts_table)
    )

    result = seed_service.clear_incident_data()

    assert result == {
        "deleted_incidents": 2,
        "deleted_steps": 1,
        "deleted_attempts": 1,
    }
    incident_batch.delete_item.assert_any_call(Key={"incident_id": "inc-1"})
    incident_batch.delete_item.assert_any_call(Key={"incident_id": "inc-2"})
    step_batch.delete_item.assert_called_once_with(Key={"step_id": "step-1"})
    attempt_batch.delete_item.assert_called_once_with(Key={"step_id": "step-1", "attempt": 1})
