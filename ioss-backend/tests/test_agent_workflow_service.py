import logging
from types import SimpleNamespace
from unittest.mock import Mock

from ioss_common.workflow import (
    AnalyzeAgentResultMessage,
    AnalyzeStepInput,
    ExecuteAgentResultMessage,
    IncidentStatus,
    VerifyStepInput,
)

from app.models.schemas import (
    IncidentStep,
    IncidentStepActorType,
    IncidentStepKind,
    IncidentStepState,
    RemediationStatus,
)
from app.services import agent_workflow_service


def _step(
    *,
    step_id: str = "step-123",
    incident_id: str = "inc-123",
    state: IncidentStepState = IncidentStepState.QUEUED,
    attempt: int = 1,
    max_attempts: int = 3,
    dispatch_id: str | None = "dispatch-123",
) -> IncidentStep:
    return IncidentStep(
        step_id=step_id,
        incident_id=incident_id,
        kind=IncidentStepKind.ANALYSIS,
        actor_type=IncidentStepActorType.AGENT,
        state=state,
        attempt=attempt,
        max_attempts=max_attempts,
        dispatch_id=dispatch_id,
        input_payload={"status": IncidentStatus.ANALYZING.value, "alert": {"receiver": "grafana"}},
        created_at="2026-04-03T18:00:00Z",
    )


def test_enqueue_incident_for_analysis_creates_step_and_updates_incident(
    sample_webhook, stub_config, monkeypatch, caplog
):
    caplog.set_level(logging.INFO)
    find_existing = Mock(return_value=None)
    monkeypatch.setattr(
        agent_workflow_service,
        "find_active_incident_by_fingerprint",
        find_existing,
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
    find_existing.assert_called_once_with("abc123", "2026-04-02T10:00:00Z")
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
    assert "Created and queued new incident incident_id=inc-123 step_id=step-123" in caplog.text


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
    sample_webhook, stub_config, monkeypatch, caplog
):
    caplog.set_level(logging.INFO)
    find_existing = Mock(return_value={"incident_id": "inc-existing"})
    monkeypatch.setattr(
        agent_workflow_service,
        "find_active_incident_by_fingerprint",
        find_existing,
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
    find_existing.assert_called_once_with("abc123", "2026-04-02T10:00:00Z")
    create_incident.assert_not_called()
    create_step.assert_not_called()
    queue_existing.assert_not_called()
    update_incident.assert_not_called()
    assert "Deduped alert to existing active incident incident_id=inc-existing" in caplog.text


def test_process_agent_result_message_moves_analyzing_to_pending_approval(monkeypatch):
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
    mark_in_progress = Mock(return_value=True)
    mark_completed = Mock(return_value=True)
    create_step = Mock(return_value="step-remediation")
    update_incident = Mock()
    monkeypatch.setattr(
        agent_workflow_service, "mark_step_and_attempt_in_progress", mark_in_progress
    )
    monkeypatch.setattr(agent_workflow_service, "mark_step_and_attempt_completed", mark_completed)
    monkeypatch.setattr(agent_workflow_service, "create_incident_step", create_step)
    monkeypatch.setattr(agent_workflow_service, "update_incident_status", update_incident)

    outcome = agent_workflow_service.process_agent_result_message(
        AnalyzeAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "analyzing",
                "attempt": 1,
                "dispatch_id": "dispatch-123",
                "result_status": "completed",
                "result_payload": {
                    "summary": "Need restart",
                    "decision": "execute",
                    "remediation_plan": {
                        "summary": "Restart deployment api",
                        "justification": "The deployment should be restarted.",
                        "risk_summary": "Brief interruption possible.",
                        "consequence_if_rejected": "Incident will be escalated.",
                        "execution_payload": {
                            "action_type": "restart_deployment",
                            "params": {"deployment_name": "api"},
                        },
                    },
                },
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    mark_in_progress.assert_called_once_with("step-123", attempt=1, dispatch_id="dispatch-123")
    mark_completed.assert_called_once_with(
        "step-123",
        attempt=1,
        dispatch_id="dispatch-123",
        result_status="completed",
        result_payload={
            "summary": "Need restart",
            "decision": "execute",
            "remediation_plan": {
                "summary": "Restart deployment api",
                "justification": "The deployment should be restarted.",
                "risk_summary": "Brief interruption possible.",
                "consequence_if_rejected": "Incident will be escalated.",
                "execution_payload": {
                    "action_type": "restart_deployment",
                    "params": {"deployment_name": "api"},
                },
            },
        },
    )
    create_step.assert_called_once_with(
        "inc-123",
        kind=IncidentStepKind.REMEDIATION_PLAN,
        actor_type=IncidentStepActorType.AGENT,
        state=IncidentStepState.COMPLETED,
        payload={
            "summary": "Restart deployment api",
            "justification": "The deployment should be restarted.",
            "risk_summary": "Brief interruption possible.",
            "consequence_if_rejected": "Incident will be escalated.",
            "execution_payload": {
                "action_type": "restart_deployment",
                "params": {"deployment_name": "api"},
            },
        },
    )
    update_incident.assert_called_once_with(
        "inc-123",
        status=IncidentStatus.PENDING_APPROVAL,
        last_step_summary="Need restart",
        last_error="",
        remediation={
            "plan_step_id": "step-remediation",
            "status": RemediationStatus.PROPOSED.value,
            "approved_at": None,
            "approved_by": None,
            "rejected_at": None,
            "rejected_by": None,
            "rejection_reason": None,
            "execution_step_id": None,
            "failure_reason": None,
        },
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
    mark_in_progress = Mock(return_value=True)
    mark_failed = Mock(return_value=True)
    update_incident = Mock()
    monkeypatch.setattr(
        agent_workflow_service, "mark_step_and_attempt_in_progress", mark_in_progress
    )
    monkeypatch.setattr(agent_workflow_service, "mark_step_and_attempt_failed", mark_failed)
    monkeypatch.setattr(agent_workflow_service, "update_incident_status", update_incident)

    outcome = agent_workflow_service.process_agent_result_message(
        AnalyzeAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "analyzing",
                "attempt": 1,
                "dispatch_id": "dispatch-123",
                "result_status": "failed",
                "error_payload": {"message": "boom", "retryable": False},
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    mark_in_progress.assert_called_once_with("step-123", attempt=1, dispatch_id="dispatch-123")
    mark_failed.assert_called_once_with(
        "step-123",
        attempt=1,
        dispatch_id="dispatch-123",
        error_payload={"message": "boom", "retryable": False},
        result_status="failed",
    )
    update_incident.assert_called_once_with(
        "inc-123",
        status=IncidentStatus.FAILED,
        last_error="boom",
    )


def test_queue_existing_step_sets_queue_lease(stub_config, monkeypatch):
    enqueue = Mock(return_value="msg-123")
    mark_dispatched = Mock(return_value=True)
    update_step = Mock()
    update_attempt = Mock()
    monkeypatch.setattr(agent_workflow_service, "enqueue_agent_work", enqueue)
    monkeypatch.setattr(agent_workflow_service, "get_incident_step", Mock(return_value=_step()))
    monkeypatch.setattr(agent_workflow_service, "mark_step_and_attempt_dispatched", mark_dispatched)
    monkeypatch.setattr(agent_workflow_service, "update_incident_step", update_step)
    monkeypatch.setattr(agent_workflow_service, "update_incident_step_attempt", update_attempt)
    monkeypatch.setattr(
        agent_workflow_service, "_lease_expiry", Mock(return_value="2026-04-03T18:03:00Z")
    )
    monkeypatch.setattr(
        agent_workflow_service.uuid,
        "uuid4",
        Mock(return_value=SimpleNamespace(hex="abc123def4567890")),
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
        dispatch_id="dispatch-abc123def456",
        input_payload={"status": "analyzing", "alert": {"receiver": "grafana"}},
        config=stub_config,
    )
    mark_dispatched.assert_called_once_with(
        _step(),
        incident_id="inc-123",
        workflow_status="analyzing",
        attempt=2,
        dispatch_id="dispatch-abc123def456",
        claimed_until="2026-04-03T18:03:00Z",
        worker_message_id=None,
        expected_states=(
            IncidentStepState.PENDING,
            IncidentStepState.RETRY_SCHEDULED,
            IncidentStepState.QUEUED,
            IncidentStepState.IN_PROGRESS,
        ),
    )
    update_step.assert_called_once_with("step-123", worker_message_id="msg-123")
    update_attempt.assert_called_once_with("step-123", 2, worker_message_id="msg-123")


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
    mark_in_progress = Mock(return_value=True)
    mark_retry_scheduled = Mock(return_value=True)
    update_incident = Mock()
    monkeypatch.setattr(
        agent_workflow_service, "mark_step_and_attempt_in_progress", mark_in_progress
    )
    monkeypatch.setattr(
        agent_workflow_service, "mark_step_and_attempt_retry_scheduled", mark_retry_scheduled
    )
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
                "dispatch_id": "dispatch-123",
                "result_status": "failed",
                "error_payload": {"message": "timeout", "retryable": True},
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    mark_in_progress.assert_called_once_with("step-123", attempt=1, dispatch_id="dispatch-123")
    mark_retry_scheduled.assert_called_once_with(
        "step-123",
        attempt=1,
        dispatch_id="dispatch-123",
        next_attempt=2,
        next_run_at="2026-04-03T18:05:00Z",
        error_payload={"message": "timeout", "retryable": True},
        result_status="failed",
    )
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
    mark_in_progress = Mock(return_value=True)
    mark_completed = Mock(return_value=True)
    create_followup = Mock()
    monkeypatch.setattr(
        agent_workflow_service, "mark_step_and_attempt_in_progress", mark_in_progress
    )
    monkeypatch.setattr(agent_workflow_service, "mark_step_and_attempt_completed", mark_completed)
    monkeypatch.setattr(agent_workflow_service, "_create_and_queue_followup_step", create_followup)

    outcome = agent_workflow_service.process_agent_result_message(
        ExecuteAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "executing",
                "attempt": 1,
                "dispatch_id": "dispatch-123",
                "result_status": "completed",
                "result_payload": {
                    "summary": "Restart finished",
                    "decision": "verify",
                },
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    mark_in_progress.assert_called_once_with("step-123", attempt=1, dispatch_id="dispatch-123")
    mark_completed.assert_called_once_with(
        "step-123",
        attempt=1,
        dispatch_id="dispatch-123",
        result_status="completed",
        result_payload={
            "summary": "Restart finished",
            "decision": "verify",
        },
    )
    create_followup.assert_called_once_with(
        "inc-123",
        IncidentStatus.VERIFYING,
        VerifyStepInput.model_validate(
            {
                "status": "verifying",
                "execution": {
                    "summary": "Restart finished",
                    "decision": "verify",
                },
                "workflow_cycle_count": 1,
            }
        ),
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
    mark_in_progress = Mock(return_value=True)
    mark_completed = Mock(return_value=True)
    create_followup = Mock()
    monkeypatch.setattr(
        agent_workflow_service, "mark_step_and_attempt_in_progress", mark_in_progress
    )
    monkeypatch.setattr(agent_workflow_service, "mark_step_and_attempt_completed", mark_completed)
    monkeypatch.setattr(agent_workflow_service, "_create_and_queue_followup_step", create_followup)

    from ioss_common.workflow import VerifyAgentResultMessage

    outcome = agent_workflow_service.process_agent_result_message(
        VerifyAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "verifying",
                "attempt": 1,
                "dispatch_id": "dispatch-123",
                "result_status": "completed",
                "result_payload": {
                    "summary": "Issue persists after verification",
                    "decision": "reanalyze",
                },
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    mark_completed.assert_called_once_with(
        "step-123",
        attempt=1,
        dispatch_id="dispatch-123",
        result_status="completed",
        result_payload={
            "summary": "Issue persists after verification",
            "decision": "reanalyze",
        },
    )
    create_followup.assert_called_once_with(
        "inc-123",
        IncidentStatus.ANALYZING,
        AnalyzeStepInput.model_validate(
            {
                "status": "analyzing",
                "alert": {
                    "workflow_cycle_count": 2,
                    "verification": {
                        "summary": "Issue persists after verification",
                        "decision": "reanalyze",
                    },
                },
                "workflow_cycle_count": 2,
                "trigger_reason": "verification_reanalyze",
            }
        ),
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
    mark_in_progress = Mock(return_value=True)
    mark_completed = Mock(return_value=True)
    update_incident = Mock()
    create_followup = Mock()
    monkeypatch.setattr(
        agent_workflow_service, "mark_step_and_attempt_in_progress", mark_in_progress
    )
    monkeypatch.setattr(agent_workflow_service, "mark_step_and_attempt_completed", mark_completed)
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
                "dispatch_id": "dispatch-123",
                "result_status": "completed",
                "result_payload": {
                    "summary": "Issue still unresolved after multiple cycles",
                    "decision": "reanalyze",
                },
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    mark_completed.assert_called_once_with(
        "step-123",
        attempt=1,
        dispatch_id="dispatch-123",
        result_status="completed",
        result_payload={
            "summary": "Issue still unresolved after multiple cycles",
            "decision": "reanalyze",
        },
    )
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
    outcome = agent_workflow_service.process_agent_result_message(
        AnalyzeAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "analyzing",
                "attempt": 1,
                "dispatch_id": "dispatch-123",
                "result_status": "completed",
                "result_payload": {
                    "summary": "Already handled",
                    "decision": "resolve",
                },
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.STALE_DUPLICATE


def test_process_agent_result_message_ignores_lease_expired_step(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value={"incident_id": "inc-123", "status": "escalated"}),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step(state=IncidentStepState.LEASE_EXPIRED)),
    )

    outcome = agent_workflow_service.process_agent_result_message(
        AnalyzeAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "analyzing",
                "attempt": 1,
                "dispatch_id": "dispatch-123",
                "result_status": "completed",
                "result_payload": {
                    "summary": "Late result after lease expiry",
                    "decision": "resolve",
                },
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.STALE_DUPLICATE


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
    outcome = agent_workflow_service.process_agent_result_message(
        AnalyzeAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "analyzing",
                "attempt": 1,
                "dispatch_id": "dispatch-123",
                "result_status": "completed",
                "result_payload": {
                    "summary": "Late result",
                    "decision": "resolve",
                },
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.STALE_DUPLICATE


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
                "dispatch_id": "dispatch-missing",
                "result_status": "completed",
                "result_payload": {
                    "summary": "Missing step",
                    "decision": "resolve",
                },
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.INVALID


def test_process_agent_result_message_ignores_stale_dispatch_id(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value={"incident_id": "inc-123", "status": "analyzing"}),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step(dispatch_id="dispatch-current")),
    )

    outcome = agent_workflow_service.process_agent_result_message(
        AnalyzeAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "analyzing",
                "attempt": 1,
                "dispatch_id": "dispatch-old",
                "result_status": "completed",
                "result_payload": {
                    "summary": "Old dispatch",
                    "decision": "resolve",
                },
            }
        )
    )

    assert outcome == agent_workflow_service.AgentResultProcessingOutcome.STALE_DUPLICATE


def test_approve_remediation_plan_creates_execution_step_and_updates_incident(
    stub_config, monkeypatch
):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(
            side_effect=[
                {
                    "incident_id": "inc-123",
                    "status": "pending_approval",
                    "workflow_cycle_count": 1,
                    "remediation": {
                        "plan_step_id": "step-plan",
                        "status": RemediationStatus.PROPOSED.value,
                    },
                },
                {
                    "incident_id": "inc-123",
                    "status": "executing",
                },
            ]
        ),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(
            return_value=IncidentStep(
                step_id="step-plan",
                incident_id="inc-123",
                kind=IncidentStepKind.REMEDIATION_PLAN,
                actor_type=IncidentStepActorType.AGENT,
                state=IncidentStepState.COMPLETED,
                payload={
                    "summary": "Restart deployment api",
                    "execution_payload": {
                        "action_type": "restart_deployment",
                        "params": {"deployment_name": "api"},
                    },
                },
                created_at="2026-04-03T18:00:00Z",
            )
        ),
    )
    create_step = Mock(side_effect=["step-approval", "step-execution"])
    queue_step = Mock()
    update_incident = Mock()
    monkeypatch.setattr(agent_workflow_service, "create_incident_step", create_step)
    monkeypatch.setattr(agent_workflow_service, "queue_existing_step", queue_step)
    monkeypatch.setattr(agent_workflow_service, "update_incident_status", update_incident)
    monkeypatch.setattr(
        agent_workflow_service, "_now_iso", Mock(return_value="2026-04-03T18:01:00Z")
    )

    result = agent_workflow_service.approve_remediation_plan(
        "inc-123",
        plan_step_id="step-plan",
        user={"email": "operator@example.com"},
        config=stub_config,
    )

    assert result["status"] == "executing"
    assert create_step.call_args_list[0].kwargs["kind"] == IncidentStepKind.APPROVAL
    assert create_step.call_args_list[1].kwargs["kind"] == IncidentStepKind.EXECUTION
    queue_step.assert_called_once_with(
        "inc-123",
        "step-execution",
        IncidentStatus.EXECUTING,
        attempt=1,
        config=stub_config,
    )
    update_incident.assert_called_once_with(
        "inc-123",
        status=IncidentStatus.EXECUTING,
        last_step_summary="Restart deployment api",
        last_error="",
        remediation={
            "plan_step_id": "step-plan",
            "status": RemediationStatus.DISPATCHED.value,
            "approved_at": "2026-04-03T18:01:00Z",
            "approved_by": "operator@example.com",
            "rejected_at": None,
            "rejected_by": None,
            "rejection_reason": None,
            "execution_step_id": "step-execution",
            "failure_reason": None,
        },
    )


def test_reject_remediation_plan_escalates_incident(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(
            side_effect=[
                {
                    "incident_id": "inc-123",
                    "status": "pending_approval",
                    "remediation": {
                        "plan_step_id": "step-plan",
                        "status": RemediationStatus.PROPOSED.value,
                    },
                },
                {
                    "incident_id": "inc-123",
                    "status": "escalated",
                },
            ]
        ),
    )
    create_step = Mock(side_effect=["step-approval", "step-escalation"])
    update_incident = Mock()
    monkeypatch.setattr(agent_workflow_service, "create_incident_step", create_step)
    monkeypatch.setattr(agent_workflow_service, "update_incident_status", update_incident)
    monkeypatch.setattr(
        agent_workflow_service, "_now_iso", Mock(return_value="2026-04-03T18:02:00Z")
    )

    result = agent_workflow_service.reject_remediation_plan(
        "inc-123",
        plan_step_id="step-plan",
        reason="Needs manual review",
        user={"sub": "user-123"},
    )

    assert result["status"] == "escalated"
    assert create_step.call_args_list[0].kwargs["kind"] == IncidentStepKind.APPROVAL
    assert create_step.call_args_list[1].kwargs["kind"] == IncidentStepKind.ESCALATION
    update_incident.assert_called_once_with(
        "inc-123",
        status=IncidentStatus.ESCALATED,
        last_step_summary="Remediation rejected and escalated.",
        last_error="Needs manual review",
        remediation={
            "plan_step_id": "step-plan",
            "status": RemediationStatus.REJECTED.value,
            "approved_at": None,
            "approved_by": None,
            "rejected_at": "2026-04-03T18:02:00Z",
            "rejected_by": "user-123",
            "rejection_reason": "Needs manual review",
            "execution_step_id": None,
            "failure_reason": None,
        },
    )
