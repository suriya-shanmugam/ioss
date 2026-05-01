import logging
from types import SimpleNamespace
from unittest.mock import Mock

from ioss_common.workflow import (
    AnalyzeAgentResultMessage,
    ExecuteAgentResultMessage,
    IncidentStatus,
)

from app.models import (
    IncidentDetail,
    IncidentRemediation,
    IncidentStep,
    IncidentStepActorType,
    IncidentStepKind,
    IncidentStepState,
)
from app.repositories.workflow_transaction_repository import QueuedStepTransitionResult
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


def _incident(
    *,
    incident_id: str = "inc-123",
    status: IncidentStatus = IncidentStatus.ANALYZING,
    workflow_cycle_count: int = 1,
    remediation: IncidentRemediation | None = None,
) -> IncidentDetail:
    return IncidentDetail(
        incident_id=incident_id,
        created_at="2026-04-03T18:00:00Z",
        status=status,
        alert_name="HighCPUUsage",
        severity="critical",
        grafana_metadata={"labels": {}, "annotations": {}},
        workflow_cycle_count=workflow_cycle_count,
        remediation=remediation,
        steps=[],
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


def test_enqueue_incident_for_analysis_ignores_empty_alerts(stub_config, monkeypatch):
    payload = agent_workflow_service.GrafanaWebhook.model_construct(
        receiver="grafana",
        status="firing",
        alerts=[],
        groupKey="alert-group",
    )

    create_incident = Mock()
    create_step = Mock()
    monkeypatch.setattr(agent_workflow_service, "create_incident_in_db", create_incident)
    monkeypatch.setattr(agent_workflow_service, "create_incident_step", create_step)

    incident_id = agent_workflow_service.enqueue_incident_for_analysis(payload, config=stub_config)

    assert incident_id is None
    create_incident.assert_not_called()
    create_step.assert_not_called()


def test_enqueue_incident_for_analysis_reuses_existing_fingerprint_match(
    sample_webhook, stub_config, monkeypatch, caplog
):
    caplog.set_level(logging.INFO)
    find_existing = Mock(return_value=_incident(incident_id="inc-existing"))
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


def test_process_agent_result_message_moves_analyzing_to_executing(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.ANALYZING)),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step()),
    )
    mark_in_progress = Mock(return_value=True)
    complete_and_queue = Mock(
        return_value=QueuedStepTransitionResult(
            step_id="step-execution", dispatch_id="dispatch-execution"
        )
    )
    enqueue_step = Mock()
    monkeypatch.setattr(
        agent_workflow_service, "mark_step_and_attempt_in_progress", mark_in_progress
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "complete_step_and_queue_followup",
        complete_and_queue,
    )
    monkeypatch.setattr(agent_workflow_service, "_enqueue_step_message", enqueue_step)

    outcome = agent_workflow_service.process_agent_result_message_with_details(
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
                    "diagnosis_context": {
                        "incident_summary": "api deployment is degraded",
                        "scope": {
                            "namespace": "default",
                            "service": "api",
                            "workload_kind": "Deployment",
                            "workload_name": "api",
                        },
                        "hypothesis": {
                            "category": "crash_loop",
                            "statement": "One or more api pods are crashing.",
                            "confidence": "high",
                        },
                        "evidence": [
                            {
                                "source": "kubernetes",
                                "summary": "deployment has unavailable replicas",
                            }
                        ],
                        "candidate_targets": {
                            "deployment_name": "api",
                            "pod_names": ["api-123"],
                            "node_names": [],
                        },
                    },
                },
            }
        )
    )

    assert outcome.outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    mark_in_progress.assert_called_once_with(
        "step-123",
        incident_id="inc-123",
        attempt=1,
        dispatch_id="dispatch-123",
        langfuse_trace_id=None,
        langfuse_trace_url=None,
    )
    assert complete_and_queue.call_args.kwargs["current_status"] is IncidentStatus.ANALYZING
    assert complete_and_queue.call_args.kwargs["next_status"] is IncidentStatus.EXECUTING
    assert (
        complete_and_queue.call_args.kwargs["incident_updates"].status is IncidentStatus.EXECUTING
    )
    enqueue_step.assert_called_once()


def test_process_agent_result_message_analysis_execute_commits_transaction_before_enqueue(
    monkeypatch,
):
    call_order = []
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.ANALYZING)),
    )
    monkeypatch.setattr(agent_workflow_service, "get_incident_step", Mock(return_value=_step()))
    monkeypatch.setattr(
        agent_workflow_service, "mark_step_and_attempt_in_progress", Mock(return_value=True)
    )
    transition = Mock(
        side_effect=lambda **kwargs: call_order.append(("transact", kwargs))
        or QueuedStepTransitionResult(
            step_id="step-execution",
            dispatch_id="dispatch-execution",
        )
    )
    enqueue_step = Mock(side_effect=lambda *args, **kwargs: call_order.append(("enqueue", kwargs)))
    monkeypatch.setattr(agent_workflow_service, "complete_step_and_queue_followup", transition)
    monkeypatch.setattr(agent_workflow_service, "_enqueue_step_message", enqueue_step)

    outcome = agent_workflow_service.process_agent_result_message_with_details(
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
                    "diagnosis_context": {
                        "incident_summary": "api deployment is degraded",
                        "scope": {
                            "namespace": "default",
                            "service": "api",
                            "workload_kind": "Deployment",
                            "workload_name": "api",
                        },
                        "hypothesis": {
                            "category": "crash_loop",
                            "statement": "One or more api pods are crashing.",
                            "confidence": "high",
                        },
                        "evidence": [],
                        "candidate_targets": {
                            "deployment_name": "api",
                            "pod_names": ["api-123"],
                            "node_names": [],
                        },
                    },
                },
            }
        )
    )

    assert outcome.outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    assert [entry[0] for entry in call_order] == ["transact", "enqueue"]
    assert transition.call_args.kwargs["current_status"] is IncidentStatus.ANALYZING
    assert transition.call_args.kwargs["incident_updates"].status is IncidentStatus.EXECUTING


def test_process_agent_result_message_marks_failed_on_non_retryable_error(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.ANALYZING)),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step(max_attempts=1)),
    )
    mark_in_progress = Mock(return_value=True)
    transition = Mock(
        return_value=QueuedStepTransitionResult(
            step_id="step-execution", dispatch_id="dispatch-execution"
        )
    )
    monkeypatch.setattr(
        agent_workflow_service, "mark_step_and_attempt_in_progress", mark_in_progress
    )
    monkeypatch.setattr(agent_workflow_service, "fail_step_and_transition_incident", transition)

    outcome = agent_workflow_service.process_agent_result_message_with_details(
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

    assert outcome.outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    mark_in_progress.assert_called_once_with(
        "step-123",
        incident_id="inc-123",
        attempt=1,
        dispatch_id="dispatch-123",
        langfuse_trace_id=None,
        langfuse_trace_url=None,
    )
    transition.assert_called_once()


def test_queue_existing_step_sets_queue_lease(stub_config, monkeypatch):
    enqueue = Mock(return_value="msg-123")
    mark_dispatched = Mock(return_value=True)
    monkeypatch.setattr(agent_workflow_service, "enqueue_agent_work", enqueue)
    monkeypatch.setattr(agent_workflow_service, "get_incident_step", Mock(return_value=_step()))
    monkeypatch.setattr(agent_workflow_service, "mark_step_and_attempt_dispatched", mark_dispatched)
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
        expected_states=(
            IncidentStepState.PENDING,
            IncidentStepState.RETRY_SCHEDULED,
            IncidentStepState.QUEUED,
            IncidentStepState.IN_PROGRESS,
        ),
    )


def test_process_agent_result_message_retryable_failure_schedules_retry(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.ANALYZING)),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step()),
    )
    mark_in_progress = Mock(return_value=True)
    transition = Mock(
        return_value=QueuedStepTransitionResult(
            step_id="step-execution", dispatch_id="dispatch-execution"
        )
    )
    monkeypatch.setattr(
        agent_workflow_service, "mark_step_and_attempt_in_progress", mark_in_progress
    )
    monkeypatch.setattr(
        agent_workflow_service, "schedule_step_retry_and_record_incident", transition
    )
    monkeypatch.setattr(
        agent_workflow_service, "_retry_time", Mock(return_value="2026-04-03T18:05:00Z")
    )

    outcome = agent_workflow_service.process_agent_result_message_with_details(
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

    assert outcome.outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    mark_in_progress.assert_called_once_with(
        "step-123",
        incident_id="inc-123",
        attempt=1,
        dispatch_id="dispatch-123",
        langfuse_trace_id=None,
        langfuse_trace_url=None,
    )
    transition.assert_called_once()


def test_process_agent_result_message_moves_executing_to_verifying(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.EXECUTING)),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step()),
    )
    mark_in_progress = Mock(return_value=True)
    complete_and_queue = Mock(
        return_value=QueuedStepTransitionResult(step_id="step-verify", dispatch_id="dispatch-next")
    )
    enqueue_step = Mock()
    monkeypatch.setattr(
        agent_workflow_service, "mark_step_and_attempt_in_progress", mark_in_progress
    )
    monkeypatch.setattr(
        agent_workflow_service, "complete_step_and_queue_followup", complete_and_queue
    )
    monkeypatch.setattr(agent_workflow_service, "_enqueue_step_message", enqueue_step)

    outcome = agent_workflow_service.process_agent_result_message_with_details(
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

    assert outcome.outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    mark_in_progress.assert_called_once_with(
        "step-123",
        incident_id="inc-123",
        attempt=1,
        dispatch_id="dispatch-123",
        langfuse_trace_id=None,
        langfuse_trace_url=None,
    )
    assert complete_and_queue.call_args.kwargs["next_status"] is IncidentStatus.VERIFYING
    assert complete_and_queue.call_args.kwargs["incident_updates"].actions == []
    enqueue_step.assert_called_once()


def test_process_agent_result_message_execute_verify_commits_transaction_before_enqueue(
    monkeypatch,
):
    call_order = []
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.EXECUTING)),
    )
    monkeypatch.setattr(agent_workflow_service, "get_incident_step", Mock(return_value=_step()))
    monkeypatch.setattr(
        agent_workflow_service, "mark_step_and_attempt_in_progress", Mock(return_value=True)
    )
    monkeypatch.setattr(
        agent_workflow_service, "_now_iso", Mock(return_value="2026-04-03T18:01:00Z")
    )
    monkeypatch.setattr(
        agent_workflow_service, "_lease_expiry", Mock(return_value="2026-04-03T18:04:00Z")
    )
    monkeypatch.setattr(
        agent_workflow_service.uuid,
        "uuid4",
        Mock(
            side_effect=[
                SimpleNamespace(hex="dispatch1234567890"),
                SimpleNamespace(hex="stepfeedfacebeef"),
            ]
        ),
    )
    transition = Mock(
        side_effect=lambda **kwargs: call_order.append(("transact", kwargs))
        or QueuedStepTransitionResult(
            step_id="step-feedface",
            dispatch_id="dispatch-dispatch1234",
        )
    )
    enqueue_step = Mock(side_effect=lambda *args, **kwargs: call_order.append(("enqueue", kwargs)))
    monkeypatch.setattr(agent_workflow_service, "complete_step_and_queue_followup", transition)
    monkeypatch.setattr(agent_workflow_service, "_enqueue_step_message", enqueue_step)

    outcome = agent_workflow_service.process_agent_result_message_with_details(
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

    assert outcome.outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    assert [entry[0] for entry in call_order] == ["transact", "enqueue"]
    transition_kwargs = call_order[0][1]
    assert transition_kwargs["current_status"] is IncidentStatus.EXECUTING
    assert transition_kwargs["incident_updates"].status is IncidentStatus.VERIFYING


def test_process_agent_result_message_execution_maps_ledger_entries_to_actions(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.EXECUTING)),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step()),
    )
    monkeypatch.setattr(
        agent_workflow_service, "mark_step_and_attempt_in_progress", Mock(return_value=True)
    )
    complete_and_queue = Mock(
        return_value=QueuedStepTransitionResult(step_id="step-verify", dispatch_id="dispatch-next")
    )
    monkeypatch.setattr(
        agent_workflow_service, "complete_step_and_queue_followup", complete_and_queue
    )
    monkeypatch.setattr(agent_workflow_service, "_enqueue_step_message", Mock())

    outcome = agent_workflow_service.process_agent_result_message_with_details(
        ExecuteAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "executing",
                "attempt": 1,
                "dispatch_id": "dispatch-123",
                "result_status": "completed",
                "result_payload": {
                    "summary": "Image restored",
                    "decision": "verify",
                    "data": {
                        "execution_ledger": {
                            "entries": [
                                {
                                    "tool": "mcp:kubernetes:resources_get",
                                    "args": {
                                        "apiVersion": "apps/v1",
                                        "kind": "Deployment",
                                        "name": "cartservice",
                                        "namespace": "online-boutique",
                                    },
                                    "insight": "Confirmed the deployment is using the invalid image.",
                                    "result": {
                                        "content": [
                                            {
                                                "type": "text",
                                                "text": "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: cartservice\n",
                                            }
                                        ],
                                        "isError": False,
                                    },
                                    "created_at": 1777602560.1385777,
                                },
                                {
                                    "tool": "mcp:kubernetes:resources_create_or_update",
                                    "args": {
                                        "resource": {
                                            "apiVersion": "apps/v1",
                                            "kind": "Deployment",
                                            "metadata": {
                                                "name": "cartservice",
                                                "namespace": "online-boutique",
                                            },
                                        }
                                    },
                                    "insight": "Patched the deployment back to the known-good image.",
                                    "result": {
                                        "content": [
                                            {
                                                "type": "text",
                                                "text": "# The following resources (YAML) have been created or updated successfully",
                                            }
                                        ],
                                        "isError": False,
                                    },
                                    "created_at": "1777602568.0198658",
                                },
                            ]
                        }
                    },
                },
            }
        )
    )

    assert outcome.outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    actions = complete_and_queue.call_args.kwargs["incident_updates"].actions
    assert actions is not None
    assert [action.command for action in actions] == [
        "mcp:kubernetes:resources_get Deployment/cartservice -n online-boutique",
        "mcp:kubernetes:resources_create_or_update Deployment/cartservice -n online-boutique",
    ]
    assert actions[0].explanation == "Confirmed the deployment is using the invalid image."
    assert actions[0].result.startswith("apiVersion: apps/v1 kind: Deployment")
    assert actions[0].timestamp == "1777602560.1385777"


def test_process_agent_result_message_reanalyze_increments_workflow_cycle_count(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.VERIFYING, workflow_cycle_count=1)),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step()),
    )
    mark_in_progress = Mock(return_value=True)
    complete_and_queue = Mock(
        return_value=QueuedStepTransitionResult(
            step_id="step-analysis", dispatch_id="dispatch-next"
        )
    )
    enqueue_step = Mock()
    monkeypatch.setattr(
        agent_workflow_service, "mark_step_and_attempt_in_progress", mark_in_progress
    )
    monkeypatch.setattr(
        agent_workflow_service, "complete_step_and_queue_followup", complete_and_queue
    )
    monkeypatch.setattr(agent_workflow_service, "_enqueue_step_message", enqueue_step)

    from ioss_common.workflow import VerifyAgentResultMessage

    outcome = agent_workflow_service.process_agent_result_message_with_details(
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

    assert outcome.outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    assert complete_and_queue.call_args.kwargs["next_status"] is IncidentStatus.ANALYZING
    assert complete_and_queue.call_args.kwargs["incident_updates"].workflow_cycle_count == 2
    enqueue_step.assert_called_once()


def test_process_agent_result_message_verify_reanalyze_commits_transaction_before_enqueue(
    monkeypatch,
):
    from ioss_common.workflow import VerifyAgentResultMessage

    call_order = []
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.VERIFYING, workflow_cycle_count=1)),
    )
    monkeypatch.setattr(agent_workflow_service, "get_incident_step", Mock(return_value=_step()))
    monkeypatch.setattr(
        agent_workflow_service, "mark_step_and_attempt_in_progress", Mock(return_value=True)
    )
    monkeypatch.setattr(
        agent_workflow_service, "_now_iso", Mock(return_value="2026-04-03T18:01:00Z")
    )
    monkeypatch.setattr(
        agent_workflow_service, "_lease_expiry", Mock(return_value="2026-04-03T18:04:00Z")
    )
    monkeypatch.setattr(
        agent_workflow_service.uuid,
        "uuid4",
        Mock(
            side_effect=[
                SimpleNamespace(hex="dispatch1234567890"),
                SimpleNamespace(hex="stepfeedfacebeef"),
            ]
        ),
    )
    transition = Mock(
        side_effect=lambda **kwargs: call_order.append(("transact", kwargs))
        or QueuedStepTransitionResult(
            step_id="step-feedface",
            dispatch_id="dispatch-dispatch1234",
        )
    )
    enqueue_step = Mock(side_effect=lambda *args, **kwargs: call_order.append(("enqueue", kwargs)))
    monkeypatch.setattr(agent_workflow_service, "complete_step_and_queue_followup", transition)
    monkeypatch.setattr(agent_workflow_service, "_enqueue_step_message", enqueue_step)

    outcome = agent_workflow_service.process_agent_result_message_with_details(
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

    assert outcome.outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    assert [entry[0] for entry in call_order] == ["transact", "enqueue"]
    transition_kwargs = call_order[0][1]
    assert transition_kwargs["current_status"] is IncidentStatus.VERIFYING
    assert transition_kwargs["incident_updates"].status is IncidentStatus.ANALYZING


def test_process_agent_result_message_escalates_when_analysis_cycle_limit_reached(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.VERIFYING, workflow_cycle_count=3)),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step()),
    )
    mark_in_progress = Mock(return_value=True)
    complete_and_update = Mock(return_value=True)
    monkeypatch.setattr(
        agent_workflow_service, "mark_step_and_attempt_in_progress", mark_in_progress
    )
    monkeypatch.setattr(
        agent_workflow_service, "complete_step_and_update_incident", complete_and_update
    )

    from ioss_common.workflow import VerifyAgentResultMessage

    outcome = agent_workflow_service.process_agent_result_message_with_details(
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

    assert outcome.outcome == agent_workflow_service.AgentResultProcessingOutcome.APPLIED
    assert (
        complete_and_update.call_args.kwargs["incident_updates"].status is IncidentStatus.ESCALATED
    )
    assert complete_and_update.call_args.kwargs["incident_updates"].workflow_cycle_count == 3


def test_process_agent_result_message_ignores_completed_step_duplicate(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.RESOLVED)),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step(state=IncidentStepState.COMPLETED)),
    )
    outcome = agent_workflow_service.process_agent_result_message_with_details(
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

    assert outcome.outcome == agent_workflow_service.AgentResultProcessingOutcome.STALE_DUPLICATE
    assert outcome.reason is agent_workflow_service.AgentResultProcessingReason.TERMINAL_STEP_STATE


def test_process_agent_result_message_ignores_lease_expired_step(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.ESCALATED)),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step(state=IncidentStepState.LEASE_EXPIRED)),
    )

    outcome = agent_workflow_service.process_agent_result_message_with_details(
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

    assert outcome.outcome == agent_workflow_service.AgentResultProcessingOutcome.STALE_DUPLICATE
    assert outcome.reason is agent_workflow_service.AgentResultProcessingReason.TERMINAL_STEP_STATE


def test_process_agent_result_message_ignores_older_attempt(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.ANALYZING)),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step(attempt=2, state=IncidentStepState.QUEUED)),
    )
    outcome = agent_workflow_service.process_agent_result_message_with_details(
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

    assert outcome.outcome == agent_workflow_service.AgentResultProcessingOutcome.STALE_DUPLICATE
    assert outcome.reason is agent_workflow_service.AgentResultProcessingReason.OLDER_ATTEMPT


def test_process_agent_result_message_marks_missing_step_invalid(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.ANALYZING)),
    )
    monkeypatch.setattr(agent_workflow_service, "get_incident_step", Mock(return_value=None))

    outcome = agent_workflow_service.process_agent_result_message_with_details(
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

    assert outcome.outcome == agent_workflow_service.AgentResultProcessingOutcome.INVALID
    assert outcome.reason is agent_workflow_service.AgentResultProcessingReason.STEP_NOT_FOUND


def test_process_agent_result_message_ignores_stale_dispatch_id(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value=_incident(status=IncidentStatus.ANALYZING)),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(return_value=_step(dispatch_id="dispatch-current")),
    )

    outcome = agent_workflow_service.process_agent_result_message_with_details(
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

    assert outcome.outcome == agent_workflow_service.AgentResultProcessingOutcome.STALE_DUPLICATE
    assert outcome.reason is agent_workflow_service.AgentResultProcessingReason.DISPATCH_MISMATCH
