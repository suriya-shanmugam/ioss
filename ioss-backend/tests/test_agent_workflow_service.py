from unittest.mock import Mock

from ioss_common.workflow import (
    AnalyzeAgentResultMessage,
    ExecuteAgentResultMessage,
    IncidentStatus,
)

from app.models.schemas import (
    IncidentStep,
    IncidentStepState,
)
from app.services import agent_workflow_service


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


def test_enqueue_incident_for_analysis_creates_step_and_updates_incident(
    sample_webhook, stub_config, monkeypatch
):
    monkeypatch.setattr(
        agent_workflow_service,
        "find_active_incident_by_fingerprint",
        Mock(return_value=None),
    )
    monkeypatch.setattr(
        agent_workflow_service, "create_incident_in_db", Mock(return_value="inc-123")
    )
    monkeypatch.setattr(
        agent_workflow_service, "create_incident_step", Mock(return_value="step-123")
    )
    queue_existing = Mock()
    update_incident = Mock()
    monkeypatch.setattr(agent_workflow_service, "queue_existing_step", queue_existing)
    monkeypatch.setattr(agent_workflow_service, "update_incident_status", update_incident)

    incident_id = agent_workflow_service.enqueue_incident_for_analysis(
        sample_webhook, config=stub_config
    )

    assert incident_id == "inc-123"
    queue_existing.assert_called_once_with(
        "inc-123",
        "step-123",
        IncidentStatus.ANALYZING,
        attempt=1,
        config=stub_config,
    )
    update_incident.assert_called_once_with(
        "inc-123",
        status=IncidentStatus.ANALYZING,
        last_step_summary="Analysis queued.",
        last_error="",
    )


def test_enqueue_incident_for_analysis_ignores_non_firing_webhook(
    sample_webhook, stub_config, monkeypatch
):
    payload = sample_webhook.model_copy(deep=True)
    payload.status = "resolved"

    create_incident = Mock()
    monkeypatch.setattr(agent_workflow_service, "create_incident_in_db", create_incident)

    incident_id = agent_workflow_service.enqueue_incident_for_analysis(payload, config=stub_config)

    assert incident_id is None
    create_incident.assert_not_called()


def test_enqueue_incident_for_analysis_reuses_existing_fingerprint_match(
    sample_webhook, stub_config, monkeypatch
):
    monkeypatch.setattr(
        agent_workflow_service,
        "find_active_incident_by_fingerprint",
        Mock(return_value={"incident_id": "inc-existing"}),
    )
    create_incident = Mock()
    create_step = Mock()
    queue_existing = Mock()
    update_incident = Mock()
    monkeypatch.setattr(agent_workflow_service, "create_incident_in_db", create_incident)
    monkeypatch.setattr(agent_workflow_service, "create_incident_step", create_step)
    monkeypatch.setattr(agent_workflow_service, "queue_existing_step", queue_existing)
    monkeypatch.setattr(agent_workflow_service, "update_incident_status", update_incident)

    incident_id = agent_workflow_service.enqueue_incident_for_analysis(
        sample_webhook, config=stub_config
    )

    assert incident_id == "inc-existing"
    create_incident.assert_not_called()
    create_step.assert_not_called()
    queue_existing.assert_not_called()
    update_incident.assert_not_called()


def test_process_agent_result_message_moves_analyzing_to_executing(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value={"incident_id": "inc-123", "status": "analyzing"}),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step()),
    )
    update_step = Mock()
    create_followup = Mock()
    monkeypatch.setattr(agent_workflow_service, "update_incident_step", update_step)
    monkeypatch.setattr(agent_workflow_service, "_create_and_queue_followup_step", create_followup)

    outcome = agent_workflow_service.process_agent_result_message(
        AnalyzeAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "analyzing",
                "attempt": 1,
                "result_status": "completed",
                "result_payload": {
                    "summary": "Need restart",
                    "decision": "execute",
                    "execution_payload": {
                        "action_type": "restart_deployment",
                        "params": {"deployment_name": "api"},
                    },
                },
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    assert update_step.call_args_list[0].kwargs == {"state": IncidentStepState.IN_PROGRESS}
    assert update_step.call_args_list[1].kwargs == {
        "state": IncidentStepState.COMPLETED,
        "result_payload": {
            "summary": "Need restart",
            "decision": "execute",
            "execution_payload": {
                "action_type": "restart_deployment",
                "params": {"deployment_name": "api"},
            },
        },
        "error_payload": None,
        "clear_claimed_until": True,
    }
    create_followup.assert_called_once_with(
        "inc-123",
        IncidentStatus.EXECUTING,
        {
            "status": "executing",
            "analysis": {
                "summary": "Need restart",
                "decision": "execute",
                "execution_payload": {
                    "action_type": "restart_deployment",
                    "params": {"deployment_name": "api"},
                },
            },
        },
        last_step_summary="Need restart",
    )


def test_process_agent_result_message_marks_failed_on_non_retryable_error(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value={"incident_id": "inc-123", "status": "analyzing"}),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step(max_attempts=1)),
    )
    update_step = Mock()
    update_incident = Mock()
    monkeypatch.setattr(agent_workflow_service, "update_incident_step", update_step)
    monkeypatch.setattr(agent_workflow_service, "update_incident_status", update_incident)

    outcome = agent_workflow_service.process_agent_result_message(
        AnalyzeAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "analyzing",
                "attempt": 1,
                "result_status": "failed",
                "error_payload": {"message": "boom", "retryable": False},
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    assert update_step.call_args_list[0].kwargs == {"state": IncidentStepState.IN_PROGRESS}
    assert update_step.call_args_list[1].kwargs == {
        "state": IncidentStepState.FAILED,
        "error_payload": {"message": "boom", "retryable": False},
        "clear_claimed_until": True,
    }
    update_incident.assert_called_once_with(
        "inc-123",
        status=IncidentStatus.FAILED,
        last_error="boom",
    )


def test_queue_existing_step_sets_queue_lease(stub_config, monkeypatch):
    enqueue = Mock(return_value="msg-123")
    update_step = Mock()
    monkeypatch.setattr(agent_workflow_service, "enqueue_agent_work", enqueue)
    monkeypatch.setattr(agent_workflow_service, "get_incident_step", Mock(return_value=_step()))
    monkeypatch.setattr(agent_workflow_service, "update_incident_step", update_step)
    monkeypatch.setattr(
        agent_workflow_service, "_lease_expiry", Mock(return_value="2026-04-03T18:03:00Z")
    )

    agent_workflow_service.queue_existing_step(
        "inc-123",
        "step-123",
        IncidentStatus.ANALYZING,
        attempt=2,
        config=stub_config,
    )

    enqueue.assert_called_once_with(
        "inc-123",
        "step-123",
        IncidentStatus.ANALYZING,
        attempt=2,
        input_payload={"status": "analyzing", "alert": {"receiver": "grafana"}},
        config=stub_config,
    )
    update_step.assert_called_once_with(
        "step-123",
        state=IncidentStepState.QUEUED,
        worker_message_id="msg-123",
        claimed_until="2026-04-03T18:03:00Z",
        clear_next_run_at=True,
    )


def test_process_agent_result_message_retryable_failure_schedules_retry(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value={"incident_id": "inc-123", "status": "analyzing"}),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step()),
    )
    update_step = Mock()
    update_incident = Mock()
    monkeypatch.setattr(agent_workflow_service, "update_incident_step", update_step)
    monkeypatch.setattr(agent_workflow_service, "update_incident_status", update_incident)
    monkeypatch.setattr(
        agent_workflow_service, "_retry_time", Mock(return_value="2026-04-03T18:05:00Z")
    )

    outcome = agent_workflow_service.process_agent_result_message(
        AnalyzeAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "analyzing",
                "attempt": 1,
                "result_status": "failed",
                "error_payload": {"message": "timeout", "retryable": True},
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    assert update_step.call_args_list[0].kwargs == {"state": IncidentStepState.IN_PROGRESS}
    assert update_step.call_args_list[1].kwargs == {
        "state": IncidentStepState.RETRY_SCHEDULED,
        "attempt": 2,
        "next_run_at": "2026-04-03T18:05:00Z",
        "error_payload": {"message": "timeout", "retryable": True},
        "clear_claimed_until": True,
    }
    update_incident.assert_called_once_with("inc-123", last_error="timeout")


def test_process_agent_result_message_moves_executing_to_verifying(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value={"incident_id": "inc-123", "status": "executing"}),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step()),
    )
    update_step = Mock()
    create_followup = Mock()
    monkeypatch.setattr(agent_workflow_service, "update_incident_step", update_step)
    monkeypatch.setattr(agent_workflow_service, "_create_and_queue_followup_step", create_followup)

    outcome = agent_workflow_service.process_agent_result_message(
        ExecuteAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "executing",
                "attempt": 1,
                "result_status": "completed",
                "result_payload": {
                    "summary": "Restart finished",
                    "decision": "verify",
                },
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    assert update_step.call_args_list[0].kwargs == {"state": IncidentStepState.IN_PROGRESS}
    assert update_step.call_args_list[1].kwargs == {
        "state": IncidentStepState.COMPLETED,
        "result_payload": {
            "summary": "Restart finished",
            "decision": "verify",
        },
        "error_payload": None,
        "clear_claimed_until": True,
    }
    create_followup.assert_called_once_with(
        "inc-123",
        IncidentStatus.VERIFYING,
        {
            "status": "verifying",
            "execution": {
                "summary": "Restart finished",
                "decision": "verify",
            },
        },
        last_step_summary="Restart finished",
    )


def test_process_agent_result_message_reanalyze_increments_workflow_cycle_count(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(
            return_value={
                "incident_id": "inc-123",
                "status": "verifying",
                "workflow_cycle_count": 1,
            }
        ),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step()),
    )
    update_step = Mock()
    create_followup = Mock()
    monkeypatch.setattr(agent_workflow_service, "update_incident_step", update_step)
    monkeypatch.setattr(agent_workflow_service, "_create_and_queue_followup_step", create_followup)

    from ioss_common.workflow import VerifyAgentResultMessage

    outcome = agent_workflow_service.process_agent_result_message(
        VerifyAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "verifying",
                "attempt": 1,
                "result_status": "completed",
                "result_payload": {
                    "summary": "Issue persists after verification",
                    "decision": "reanalyze",
                },
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    create_followup.assert_called_once_with(
        "inc-123",
        IncidentStatus.ANALYZING,
        {
            "status": "analyzing",
            "verification": {
                "summary": "Issue persists after verification",
                "decision": "reanalyze",
            },
        },
        last_step_summary="Issue persists after verification",
        workflow_cycle_count=2,
    )


def test_process_agent_result_message_escalates_when_analysis_cycle_limit_reached(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(
            return_value={
                "incident_id": "inc-123",
                "status": "verifying",
                "workflow_cycle_count": 3,
            }
        ),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step()),
    )
    update_step = Mock()
    update_incident = Mock()
    create_followup = Mock()
    monkeypatch.setattr(agent_workflow_service, "update_incident_step", update_step)
    monkeypatch.setattr(agent_workflow_service, "update_incident_status", update_incident)
    monkeypatch.setattr(agent_workflow_service, "_create_and_queue_followup_step", create_followup)

    from ioss_common.workflow import VerifyAgentResultMessage

    outcome = agent_workflow_service.process_agent_result_message(
        VerifyAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "verifying",
                "attempt": 1,
                "result_status": "completed",
                "result_payload": {
                    "summary": "Issue still unresolved after multiple cycles",
                    "decision": "reanalyze",
                },
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    create_followup.assert_not_called()
    update_incident.assert_called_once_with(
        "inc-123",
        status=IncidentStatus.ESCALATED,
        workflow_cycle_count=3,
        last_step_summary="Issue still unresolved after multiple cycles",
        last_error="Reached maximum analysis cycles (3) without resolution.",
    )


def test_process_agent_result_message_ignores_completed_step_duplicate(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value={"incident_id": "inc-123", "status": "resolved"}),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step(state=IncidentStepState.COMPLETED)),
    )
    update_step = Mock()
    monkeypatch.setattr(agent_workflow_service, "update_incident_step", update_step)

    outcome = agent_workflow_service.process_agent_result_message(
        AnalyzeAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "analyzing",
                "attempt": 1,
                "result_status": "completed",
                "result_payload": {
                    "summary": "Already handled",
                    "decision": "resolve",
                },
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.STALE_DUPLICATE
    update_step.assert_not_called()


def test_process_agent_result_message_ignores_older_attempt(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value={"incident_id": "inc-123", "status": "analyzing"}),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step(attempt=2, state=IncidentStepState.QUEUED)),
    )
    update_step = Mock()
    monkeypatch.setattr(agent_workflow_service, "update_incident_step", update_step)

    outcome = agent_workflow_service.process_agent_result_message(
        AnalyzeAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "analyzing",
                "attempt": 1,
                "result_status": "completed",
                "result_payload": {
                    "summary": "Late result",
                    "decision": "resolve",
                },
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.STALE_DUPLICATE
    update_step.assert_not_called()


def test_process_agent_result_message_marks_missing_step_invalid(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value={"incident_id": "inc-123", "status": "analyzing"}),
    )
    monkeypatch.setattr(agent_workflow_service, "get_incident_step", Mock(return_value=None))

    outcome = agent_workflow_service.process_agent_result_message(
        AnalyzeAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-missing",
                "status": "analyzing",
                "attempt": 1,
                "result_status": "completed",
                "result_payload": {
                    "summary": "Missing step",
                    "decision": "resolve",
                },
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.INVALID
