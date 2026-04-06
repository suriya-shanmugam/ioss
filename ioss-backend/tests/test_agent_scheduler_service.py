from unittest.mock import Mock

from ioss_common.workflow import IncidentStatus

from app.models import IncidentDetail, IncidentStep, IncidentStepState
from app.services import agent_scheduler_service


def _step(
    *,
    step_id: str = "step-123",
    incident_id: str = "inc-123",
    state: IncidentStepState = IncidentStepState.QUEUED,
    attempt: int = 1,
    max_attempts: int = 3,
) -> IncidentStep:
    return IncidentStep(
        step_id=step_id,
        incident_id=incident_id,
        state=state,
        attempt=attempt,
        max_attempts=max_attempts,
        input_payload={"status": IncidentStatus.ANALYZING.value, "alert": {"receiver": "grafana"}},
        created_at="2026-04-03T18:00:00Z",
    )


def _incident(
    *, incident_id: str = "inc-123", status: IncidentStatus = IncidentStatus.ANALYZING
) -> IncidentDetail:
    return IncidentDetail(
        incident_id=incident_id,
        created_at="2026-04-03T18:00:00Z",
        status=status,
        alert_name="HighCPUUsage",
        severity="critical",
        grafana_metadata={"labels": {}, "annotations": {}},
        steps=[],
    )


def test_process_due_steps_once_requeues_due_retry_step(stub_config, monkeypatch):
    monkeypatch.setattr(
        agent_scheduler_service,
        "list_due_retry_steps",
        Mock(return_value=[_step(state=IncidentStepState.RETRY_SCHEDULED, attempt=2)]),
    )
    monkeypatch.setattr(agent_scheduler_service, "list_stale_steps", Mock(return_value=[]))
    monkeypatch.setattr(
        agent_scheduler_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.ANALYZING)),
    )
    queue_existing = Mock()
    update_incident = Mock()
    monkeypatch.setattr(agent_scheduler_service, "queue_existing_step", queue_existing)
    monkeypatch.setattr(agent_scheduler_service, "update_incident_status", update_incident)

    count = agent_scheduler_service.process_due_steps_once(config=stub_config)

    assert count == 1
    queue_existing.assert_called_once_with(
        "inc-123",
        "step-123",
        IncidentStatus.ANALYZING,
        attempt=2,
        config=stub_config,
    )
    update_incident.assert_called_once_with(
        "inc-123",
        last_step_summary="Requeued analyzing step after retry/lease expiry.",
    )


def test_process_due_steps_once_cancels_terminal_incident_steps(stub_config, monkeypatch):
    monkeypatch.setattr(agent_scheduler_service, "list_due_retry_steps", Mock(return_value=[]))
    monkeypatch.setattr(
        agent_scheduler_service,
        "list_stale_steps",
        Mock(return_value=[_step()]),
    )
    monkeypatch.setattr(
        agent_scheduler_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.RESOLVED)),
    )
    update_step = Mock()
    monkeypatch.setattr(agent_scheduler_service, "update_incident_step", update_step)
    monkeypatch.setattr(agent_scheduler_service, "queue_existing_step", Mock())

    count = agent_scheduler_service.process_due_steps_once(config=stub_config)

    assert count == 1
    update_step.assert_called_once_with(
        "step-123",
        state=IncidentStepState.CANCELLED,
        clear_claimed_until=True,
    )


def test_process_due_steps_once_escalates_stale_in_progress_step(stub_config, monkeypatch):
    monkeypatch.setattr(agent_scheduler_service, "list_due_retry_steps", Mock(return_value=[]))
    monkeypatch.setattr(
        agent_scheduler_service,
        "list_stale_steps",
        Mock(return_value=[_step(state=IncidentStepState.IN_PROGRESS)]),
    )
    monkeypatch.setattr(
        agent_scheduler_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.EXECUTING)),
    )
    update_step = Mock()
    update_incident = Mock()
    queue_existing = Mock()
    monkeypatch.setattr(agent_scheduler_service, "update_incident_step", update_step)
    monkeypatch.setattr(agent_scheduler_service, "update_incident_status", update_incident)
    monkeypatch.setattr(agent_scheduler_service, "queue_existing_step", queue_existing)

    count = agent_scheduler_service.process_due_steps_once(config=stub_config)

    assert count == 1
    queue_existing.assert_not_called()
    update_step.assert_called_once_with(
        "step-123",
        state=IncidentStepState.LEASE_EXPIRED,
        clear_claimed_until=True,
    )
    update_incident.assert_called_once_with(
        "inc-123",
        status=IncidentStatus.ESCALATED,
        last_step_summary="Escalated executing step after in-progress lease expiry.",
        last_error=(
            "Agent step lease expired while in progress; automatic replay skipped "
            "to avoid duplicate execution."
        ),
    )
