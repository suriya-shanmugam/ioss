from unittest.mock import Mock

from app.models.schemas import IncidentStepState
from app.services import incident_step_service


def test_create_incident_step_writes_expected_item(monkeypatch):
    table = Mock()
    monkeypatch.setattr(incident_step_service, "get_incident_steps_table", Mock(return_value=table))
    monkeypatch.setattr(incident_step_service.uuid, "uuid4", Mock(return_value="abcd1234efgh5678"))

    step_id = incident_step_service.create_incident_step(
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


def test_get_incident_step_returns_item(monkeypatch):
    table = Mock()
    table.get_item.return_value = {"Item": {"step_id": "step-123"}}
    monkeypatch.setattr(incident_step_service, "get_incident_steps_table", Mock(return_value=table))

    assert incident_step_service.get_incident_step("step-123") == {"step_id": "step-123"}
