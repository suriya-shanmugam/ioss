import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from typing import Any

from ioss_common.workflow import (
    AgentResultStatus,
    AnalyzeAgentResultMessage,
    AnalyzeDecision,
    AnalyzeResultPayload,
    AnalyzeStepInput,
    BaseAgentResultMessage,
    ExecuteAgentResultMessage,
    ExecuteDecision,
    ExecuteResultPayload,
    ExecuteStepInput,
    ExecutionRequestPayload,
    IncidentStatus,
    RemediationPlanPayload,
    StepInputPayload,
    VerifyAgentResultMessage,
    VerifyDecision,
    VerifyResultPayload,
    VerifyStepInput,
)

from app.config import settings
from app.models import (
    AuthenticatedUser,
    GrafanaWebhook,
    IncidentDetail,
    IncidentRemediation,
    IncidentStepActorType,
    IncidentStepKind,
    IncidentStepState,
    IncidentWorkflowUpdate,
    RemediationStatus,
)
from app.repositories.incident_step_attempts import (
    update_incident_step_attempt,
)
from app.repositories.incident_steps import (
    create_incident_step,
    get_incident_step,
    update_incident_step,
)
from app.repositories.incidents import (
    create_incident_in_db,
    find_active_incident_by_fingerprint,
    get_incident_detail,
    update_incident_status,
)
from app.repositories.workflow_transaction_repository import (
    HistoryStepTransitionResult,
    QueuedStepTransitionResult,
    approve_remediation_and_start_execution,
    complete_step_and_create_history_step,
    complete_step_and_queue_followup,
    complete_step_and_update_incident,
    fail_step_and_transition_incident,
    mark_step_and_attempt_dispatched,
    mark_step_and_attempt_in_progress,
    reject_remediation_and_escalate,
    schedule_step_retry_and_record_incident,
)
from app.services.agent_queue_service import enqueue_agent_work
from app.services.incident_lifecycle_state_machine import (
    IncidentLifecycleEvent,
    analyze_decision_event,
    execute_decision_event,
    transition_incident,
    verify_transition_for_decision,
)

MAX_ANALYSIS_CYCLES = 3
logger = logging.getLogger(__name__)


class AgentResultProcessingOutcome(StrEnum):
    APPLIED = "applied"
    STALE_DUPLICATE = "stale_duplicate"
    INVALID = "invalid"


@dataclass(frozen=True)
class AgentResultProcessingResult:
    outcome: AgentResultProcessingOutcome
    reason: str | None = None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _remediation_plan_payload(result_payload) -> dict[str, Any]:
    remediation_plan = result_payload.remediation_plan
    if remediation_plan:
        return remediation_plan.model_dump(mode="json", exclude_none=True)
    return {
        "summary": result_payload.summary,
        "justification": result_payload.summary,
        "risk_summary": "",
        "consequence_if_rejected": "Incident will be escalated for human follow-up.",
    }


def _retry_time(seconds: int = 60) -> str:
    return (
        (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")
    )


def _lease_expiry(seconds: int) -> str:
    return (
        (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")
    )


def _require_result_payload(
    payload: AnalyzeResultPayload | ExecuteResultPayload | VerifyResultPayload | None,
) -> AnalyzeResultPayload | ExecuteResultPayload | VerifyResultPayload:
    if payload is None:
        raise ValueError("Completed agent result is missing result_payload")
    return payload


def _incident_update_values(
    *,
    status: IncidentStatus | None = None,
    workflow_cycle_count: int | None = None,
    last_step_summary: str | None = None,
    resolution_summary: str | None = None,
    last_error: str | None = None,
    remediation: IncidentRemediation | None = None,
) -> IncidentWorkflowUpdate:
    return IncidentWorkflowUpdate(
        updated_at=_now_iso(),
        status=status,
        workflow_cycle_count=workflow_cycle_count,
        last_step_summary=last_step_summary,
        resolution_summary=resolution_summary,
        last_error=last_error,
        remediation=remediation,
    )


def _enqueue_step_message(
    incident_id: str,
    *,
    step_id: str,
    status: IncidentStatus,
    attempt: int,
    dispatch_id: str,
    input_payload: StepInputPayload,
    config=settings,
) -> str:
    message_id = enqueue_agent_work(
        incident_id,
        step_id,
        status,
        attempt=attempt,
        dispatch_id=dispatch_id,
        input_payload=input_payload,
        config=config,
    )
    if message_id is None:
        raise RuntimeError(f"Agent work enqueue did not return a message id for step {step_id}")
    update_incident_step(step_id, worker_message_id=message_id)
    update_incident_step_attempt(step_id, attempt, worker_message_id=message_id)
    return message_id


def _complete_step_and_update_incident_atomically(
    *,
    incident_id: str,
    current_status: IncidentStatus,
    step_id: str,
    attempt: int,
    dispatch_id: str,
    result_payload: dict[str, Any] | None,
    result_status: str,
    incident_updates: IncidentWorkflowUpdate,
) -> bool:
    return complete_step_and_update_incident(
        incident_id=incident_id,
        current_status=current_status,
        step_id=step_id,
        attempt=attempt,
        dispatch_id=dispatch_id,
        result_payload=result_payload,
        result_status=result_status,
        incident_updates=incident_updates,
    )


def _complete_step_and_create_history_step_atomically(
    *,
    incident_id: str,
    current_status: IncidentStatus,
    step_id: str,
    attempt: int,
    dispatch_id: str,
    result_payload: dict[str, Any] | None,
    result_status: str,
    history_step_kind: IncidentStepKind,
    history_actor_type: IncidentStepActorType,
    history_payload: dict[str, Any],
    history_step_id: str | None = None,
    incident_updates: IncidentWorkflowUpdate,
) -> HistoryStepTransitionResult | None:
    return complete_step_and_create_history_step(
        incident_id=incident_id,
        current_status=current_status,
        step_id=step_id,
        attempt=attempt,
        dispatch_id=dispatch_id,
        result_payload=result_payload,
        result_status=result_status,
        history_step_kind=history_step_kind,
        history_actor_type=history_actor_type,
        history_payload=history_payload,
        history_step_id=history_step_id,
        incident_updates=incident_updates,
    )


def _complete_step_and_queue_followup_atomically(
    *,
    incident_id: str,
    current_status: IncidentStatus,
    step_id: str,
    attempt: int,
    dispatch_id: str,
    result_payload: dict[str, Any] | None,
    result_status: str,
    next_status: IncidentStatus,
    next_input_payload: Any,
    incident_updates: IncidentWorkflowUpdate,
    config=settings,
) -> QueuedStepTransitionResult | None:
    return complete_step_and_queue_followup(
        incident_id=incident_id,
        current_status=current_status,
        step_id=step_id,
        attempt=attempt,
        dispatch_id=dispatch_id,
        result_payload=result_payload,
        result_status=result_status,
        next_status=next_status,
        next_input_payload=next_input_payload,
        incident_updates=incident_updates,
        config=config,
    )


def _applied_result() -> AgentResultProcessingResult:
    return AgentResultProcessingResult(AgentResultProcessingOutcome.APPLIED)


def _rejected_result(reason: str) -> AgentResultProcessingResult:
    return AgentResultProcessingResult(AgentResultProcessingOutcome.STALE_DUPLICATE, reason)


def _handle_failed_agent_result(
    *,
    incident_id: str,
    current_status: IncidentStatus,
    step_id: str,
    step_attempt: int,
    max_attempts: int,
    attempt: int,
    dispatch_id: str,
    error_payload: dict[str, Any] | None,
    result_status: AgentResultStatus,
) -> AgentResultProcessingResult:
    retryable = bool(error_payload and error_payload.get("retryable"))
    error_message = (error_payload or {}).get("message", "Agent step failed")
    if retryable and step_attempt < max_attempts:
        next_attempt = step_attempt + 1
        updated = schedule_step_retry_and_record_incident(
            incident_id=incident_id,
            current_status=current_status,
            step_id=step_id,
            attempt=attempt,
            dispatch_id=dispatch_id,
            next_attempt=next_attempt,
            next_run_at=_retry_time(settings.AGENT_STEP_RETRY_DELAY_SECONDS),
            error_payload=error_payload,
            result_status=result_status.value,
            incident_updates=_incident_update_values(
                last_error=error_message,
            ),
        )
        if not updated:
            return _rejected_result("retry_schedule_transition_rejected")
        return _applied_result()

    if not fail_step_and_transition_incident(
        incident_id=incident_id,
        current_status=current_status,
        step_id=step_id,
        attempt=attempt,
        dispatch_id=dispatch_id,
        error_payload=error_payload,
        result_status=result_status.value,
        incident_updates=_incident_update_values(
            status=transition_incident(current_status, IncidentLifecycleEvent.AGENT_STEP_FAILED),
            last_error=error_message,
        ),
    ):
        return _rejected_result("failed_transition_rejected")
    return _applied_result()


def _handle_analyzing_result(
    *,
    incident_id: str,
    incident: IncidentDetail,
    step_id: str,
    attempt: int,
    dispatch_id: str,
    result_payload: dict[str, Any] | None,
    result_status: AgentResultStatus,
    message: AnalyzeAgentResultMessage,
) -> AgentResultProcessingResult:
    payload = _require_result_payload(message.result_payload)
    if not isinstance(payload, AnalyzeResultPayload):
        raise ValueError("Analyze result message had unexpected payload type")
    summary = payload.summary
    decision = payload.decision
    next_status = transition_incident(incident.status, analyze_decision_event(decision))
    if decision is AnalyzeDecision.EXECUTE:
        remediation_step_id = f"step-{str(uuid.uuid4())[:8]}"
        transition_result = _complete_step_and_create_history_step_atomically(
            incident_id=incident_id,
            current_status=incident.status,
            step_id=step_id,
            attempt=attempt,
            dispatch_id=dispatch_id,
            result_payload=result_payload,
            result_status=result_status.value,
            history_step_kind=IncidentStepKind.REMEDIATION_PLAN,
            history_actor_type=IncidentStepActorType.AGENT,
            history_payload=_remediation_plan_payload(payload),
            history_step_id=remediation_step_id,
            incident_updates=_incident_update_values(
                status=next_status,
                last_step_summary=summary,
                last_error="",
                remediation=IncidentRemediation(
                    plan_step_id=remediation_step_id,
                    status=RemediationStatus.PROPOSED,
                ),
            ),
        )
        if transition_result is None:
            return _rejected_result("completed_transition_rejected")
        return _applied_result()

    if not _complete_step_and_update_incident_atomically(
        incident_id=incident_id,
        current_status=incident.status,
        step_id=step_id,
        attempt=attempt,
        dispatch_id=dispatch_id,
        result_payload=result_payload,
        result_status=result_status.value,
        incident_updates=_incident_update_values(
            status=next_status,
            last_step_summary=summary,
            resolution_summary=summary if decision is AnalyzeDecision.RESOLVE else None,
            last_error="",
        ),
    ):
        return _rejected_result("completed_transition_rejected")
    return _applied_result()


def _handle_executing_result(
    *,
    incident_id: str,
    incident: IncidentDetail,
    step_id: str,
    attempt: int,
    dispatch_id: str,
    result_payload: dict[str, Any] | None,
    result_status: AgentResultStatus,
    message: ExecuteAgentResultMessage,
) -> AgentResultProcessingResult:
    payload = _require_result_payload(message.result_payload)
    if not isinstance(payload, ExecuteResultPayload):
        raise ValueError("Execute result message had unexpected payload type")
    summary = payload.summary
    decision = payload.decision
    next_status = transition_incident(incident.status, execute_decision_event(decision))
    if decision is ExecuteDecision.ESCALATE:
        if not _complete_step_and_update_incident_atomically(
            incident_id=incident_id,
            current_status=incident.status,
            step_id=step_id,
            attempt=attempt,
            dispatch_id=dispatch_id,
            result_payload=result_payload,
            result_status=result_status.value,
            incident_updates=_incident_update_values(
                status=next_status,
                last_step_summary=summary,
                last_error="",
            ),
        ):
            return _rejected_result("completed_transition_rejected")
        return _applied_result()

    next_input = VerifyStepInput(
        status=IncidentStatus.VERIFYING.value,
        execution=payload,
        workflow_cycle_count=int(incident.workflow_cycle_count),
    )
    queued_step = _complete_step_and_queue_followup_atomically(
        incident_id=incident_id,
        current_status=incident.status,
        step_id=step_id,
        attempt=attempt,
        dispatch_id=dispatch_id,
        result_payload=result_payload,
        result_status=result_status.value,
        next_status=next_status,
        next_input_payload=next_input,
        incident_updates=_incident_update_values(
            status=next_status,
            last_step_summary=summary,
            last_error="",
        ),
        config=settings,
    )
    if queued_step is None:
        return _rejected_result("completed_transition_rejected")
    _enqueue_step_message(
        incident_id,
        step_id=queued_step.step_id,
        status=next_status,
        attempt=1,
        dispatch_id=queued_step.dispatch_id,
        input_payload=next_input,
        config=settings,
    )
    return _applied_result()


def _handle_verifying_result(
    *,
    incident_id: str,
    incident: IncidentDetail,
    step_id: str,
    attempt: int,
    dispatch_id: str,
    result_payload: dict[str, Any] | None,
    result_status: AgentResultStatus,
    message: VerifyAgentResultMessage,
) -> AgentResultProcessingResult:
    payload = _require_result_payload(message.result_payload)
    if not isinstance(payload, VerifyResultPayload):
        raise ValueError("Verify result message had unexpected payload type")
    summary = payload.summary
    decision = payload.decision
    verify_transition = verify_transition_for_decision(
        decision,
        workflow_cycle_count=int(incident.workflow_cycle_count),
        max_analysis_cycles=MAX_ANALYSIS_CYCLES,
    )
    if decision is VerifyDecision.RESOLVE:
        if not _complete_step_and_update_incident_atomically(
            incident_id=incident_id,
            current_status=incident.status,
            step_id=step_id,
            attempt=attempt,
            dispatch_id=dispatch_id,
            result_payload=result_payload,
            result_status=result_status.value,
            incident_updates=_incident_update_values(
                status=verify_transition.next_status,
                last_step_summary=summary,
                resolution_summary=summary,
                last_error="",
            ),
        ):
            return _rejected_result("completed_transition_rejected")
        return _applied_result()

    if decision is VerifyDecision.REANALYZE:
        next_cycle_count = verify_transition.next_workflow_cycle_count
        if verify_transition.cycle_limit_reached:
            if not _complete_step_and_update_incident_atomically(
                incident_id=incident_id,
                current_status=incident.status,
                step_id=step_id,
                attempt=attempt,
                dispatch_id=dispatch_id,
                result_payload=result_payload,
                result_status=result_status.value,
                incident_updates=_incident_update_values(
                    status=verify_transition.next_status,
                    workflow_cycle_count=next_cycle_count,
                    last_step_summary=summary,
                    last_error=(
                        f"Reached maximum analysis cycles ({MAX_ANALYSIS_CYCLES}) without resolution."
                    ),
                ),
            ):
                return _rejected_result("completed_transition_rejected")
            return _applied_result()

        next_input = AnalyzeStepInput(
            status=IncidentStatus.ANALYZING.value,
            alert={
                "workflow_cycle_count": next_cycle_count,
                "verification": result_payload,
            },
            workflow_cycle_count=next_cycle_count,
            trigger_reason="verification_reanalyze",
        )
        queued_step = _complete_step_and_queue_followup_atomically(
            incident_id=incident_id,
            current_status=incident.status,
            step_id=step_id,
            attempt=attempt,
            dispatch_id=dispatch_id,
            result_payload=result_payload,
            result_status=result_status.value,
            next_status=verify_transition.next_status,
            next_input_payload=next_input,
            incident_updates=_incident_update_values(
                status=verify_transition.next_status,
                workflow_cycle_count=next_cycle_count,
                last_step_summary=summary,
                last_error="",
            ),
            config=settings,
        )
        if queued_step is None:
            return _rejected_result("completed_transition_rejected")
        _enqueue_step_message(
            incident_id,
            step_id=queued_step.step_id,
            status=verify_transition.next_status,
            attempt=1,
            dispatch_id=queued_step.dispatch_id,
            input_payload=next_input,
            config=settings,
        )
        return _applied_result()

    if not _complete_step_and_update_incident_atomically(
        incident_id=incident_id,
        current_status=incident.status,
        step_id=step_id,
        attempt=attempt,
        dispatch_id=dispatch_id,
        result_payload=result_payload,
        result_status=result_status.value,
        incident_updates=_incident_update_values(
            status=verify_transition.next_status,
            last_step_summary=summary,
            last_error="",
        ),
    ):
        return _rejected_result("completed_transition_rejected")
    return _applied_result()


def enqueue_incident_for_analysis(payload: GrafanaWebhook, config=settings) -> str | None:
    if payload.status != "firing":
        logger.info(
            "Ignoring Grafana webhook with top-level status=%s receiver=%s",
            payload.status,
            payload.receiver,
        )
        return None

    main_alert = payload.alerts[0]
    if main_alert.status != "firing":
        logger.info(
            "Ignoring Grafana alert with alert status=%s alertname=%s fingerprint=%s",
            main_alert.status,
            main_alert.labels.alertname,
            main_alert.fingerprint,
        )
        return None

    existing_incident = find_active_incident_by_fingerprint(
        main_alert.fingerprint,
        main_alert.startsAt,
    )
    if existing_incident:
        logger.info(
            "Deduped alert to existing active incident incident_id=%s alertname=%s fingerprint=%s",
            existing_incident.incident_id,
            main_alert.labels.alertname,
            main_alert.fingerprint,
        )
        return existing_incident.incident_id

    incident_id = create_incident_in_db(payload)
    step_id = create_incident_step(
        incident_id,
        kind=IncidentStepKind.ANALYSIS,
        actor_type=IncidentStepActorType.AGENT,
        input_payload=AnalyzeStepInput(
            status=IncidentStatus.ANALYZING.value,
            alert=payload.model_dump(mode="json"),
        ),
    )

    queue_existing_step(
        incident_id,
        step_id,
        IncidentStatus.ANALYZING,
        attempt=1,
        config=config,
    )
    update_incident_status(
        incident_id,
        status=transition_incident(IncidentStatus.NEW, IncidentLifecycleEvent.ANALYSIS_QUEUED),
        last_step_summary="Analysis queued.",
        last_error="",
    )
    logger.info(
        "Created and queued new incident incident_id=%s step_id=%s alertname=%s fingerprint=%s",
        incident_id,
        step_id,
        main_alert.labels.alertname,
        main_alert.fingerprint,
    )
    return incident_id


def process_agent_result_message(
    message: BaseAgentResultMessage | dict,
) -> AgentResultProcessingOutcome:
    return process_agent_result_message_with_details(message).outcome


def process_agent_result_message_with_details(
    message: BaseAgentResultMessage | dict,
) -> AgentResultProcessingResult:
    if not isinstance(message, BaseAgentResultMessage):
        message = _validate_agent_result_message(message)

    incident_id = message.incident_id
    step_id = message.step_id
    status = message.status.value
    attempt = message.attempt
    dispatch_id = message.dispatch_id
    result_status = message.result_status
    message_result_payload = getattr(message, "result_payload", None)
    result_payload = (
        message_result_payload.model_dump(mode="json", exclude_none=True)
        if message_result_payload
        else None
    )
    error_payload = (
        message.error_payload.model_dump(mode="json", exclude_none=True)
        if message.error_payload
        else None
    )

    incident = get_incident_detail(incident_id)
    step = get_incident_step(step_id)

    if not incident:
        return AgentResultProcessingResult(
            AgentResultProcessingOutcome.INVALID,
            f"incident_not_found incident_id={incident_id}",
        )
    if not step:
        return AgentResultProcessingResult(
            AgentResultProcessingOutcome.INVALID,
            f"step_not_found step_id={step_id}",
        )
    if step.incident_id != incident_id:
        return AgentResultProcessingResult(
            AgentResultProcessingOutcome.INVALID,
            f"step_incident_mismatch step_incident_id={step.incident_id} incident_id={incident_id}",
        )

    if step.attempt is None or step.max_attempts is None:
        return AgentResultProcessingResult(
            AgentResultProcessingOutcome.INVALID,
            f"runnable_step_missing_attempt_metadata step_id={step_id}",
        )

    if step.attempt > attempt:
        return AgentResultProcessingResult(
            AgentResultProcessingOutcome.STALE_DUPLICATE,
            f"older_attempt message_attempt={attempt} current_attempt={step.attempt}",
        )
    if step.attempt < attempt:
        return AgentResultProcessingResult(
            AgentResultProcessingOutcome.INVALID,
            f"future_attempt message_attempt={attempt} current_attempt={step.attempt}",
        )
    if step.dispatch_id and step.dispatch_id != dispatch_id:
        return AgentResultProcessingResult(
            AgentResultProcessingOutcome.STALE_DUPLICATE,
            f"dispatch_mismatch message_dispatch_id={dispatch_id} current_dispatch_id={step.dispatch_id}",
        )

    if step.state in (
        IncidentStepState.COMPLETED,
        IncidentStepState.LEASE_EXPIRED,
        IncidentStepState.FAILED,
        IncidentStepState.CANCELLED,
    ):
        return AgentResultProcessingResult(
            AgentResultProcessingOutcome.STALE_DUPLICATE,
            f"terminal_step_state step_state={step.state.value}",
        )

    if incident.status.value != status:
        if step.state in (IncidentStepState.QUEUED, IncidentStepState.IN_PROGRESS):
            return AgentResultProcessingResult(
                AgentResultProcessingOutcome.INVALID,
                f"incident_status_mismatch_active_step incident_status={incident.status.value} message_status={status}",
            )
        return AgentResultProcessingResult(
            AgentResultProcessingOutcome.STALE_DUPLICATE,
            f"incident_status_mismatch_stale incident_status={incident.status.value} message_status={status}",
        )

    if step.state not in (IncidentStepState.QUEUED, IncidentStepState.IN_PROGRESS):
        return AgentResultProcessingResult(
            AgentResultProcessingOutcome.INVALID,
            f"non_runnable_step_state step_state={step.state.value}",
        )

    if not mark_step_and_attempt_in_progress(step_id, attempt=attempt, dispatch_id=dispatch_id):
        return AgentResultProcessingResult(
            AgentResultProcessingOutcome.STALE_DUPLICATE,
            "in_progress_transition_rejected",
        )

    current_status = IncidentStatus(status)
    if result_status is AgentResultStatus.FAILED:
        return _handle_failed_agent_result(
            incident_id=incident_id,
            current_status=current_status,
            step_id=step_id,
            step_attempt=step.attempt,
            max_attempts=step.max_attempts,
            attempt=attempt,
            dispatch_id=dispatch_id,
            error_payload=error_payload,
            result_status=result_status,
        )

    if current_status is IncidentStatus.ANALYZING:
        if not isinstance(message, AnalyzeAgentResultMessage):
            raise ValueError("Analyze status requires AnalyzeAgentResultMessage")
        return _handle_analyzing_result(
            incident_id=incident_id,
            incident=incident,
            step_id=step_id,
            attempt=attempt,
            dispatch_id=dispatch_id,
            result_payload=result_payload,
            result_status=result_status,
            message=message,
        )

    if current_status is IncidentStatus.EXECUTING:
        if not isinstance(message, ExecuteAgentResultMessage):
            raise ValueError("Execute status requires ExecuteAgentResultMessage")
        return _handle_executing_result(
            incident_id=incident_id,
            incident=incident,
            step_id=step_id,
            attempt=attempt,
            dispatch_id=dispatch_id,
            result_payload=result_payload,
            result_status=result_status,
            message=message,
        )

    if current_status is IncidentStatus.VERIFYING:
        if not isinstance(message, VerifyAgentResultMessage):
            raise ValueError("Verify status requires VerifyAgentResultMessage")
        return _handle_verifying_result(
            incident_id=incident_id,
            incident=incident,
            step_id=step_id,
            attempt=attempt,
            dispatch_id=dispatch_id,
            result_payload=result_payload,
            result_status=result_status,
            message=message,
        )

    raise ValueError(f"Unsupported incident status for result processing: {status}")


def approve_remediation_plan(
    incident_id: str,
    *,
    plan_step_id: str,
    user: AuthenticatedUser,
    config=settings,
) -> IncidentDetail:
    incident = get_incident_detail(incident_id)
    if not incident:
        raise ValueError(f"Incident not found: {incident_id}")

    remediation = incident.remediation
    if incident.status is not IncidentStatus.PENDING_APPROVAL:
        raise ValueError(
            f"Incident {incident_id} is not awaiting approval: {incident.status.value}"
        )
    if remediation is None or remediation.plan_step_id != plan_step_id:
        raise ValueError("Remediation plan does not match the active proposal")
    if remediation.status is not RemediationStatus.PROPOSED:
        raise ValueError(f"Remediation plan is not pending approval: {remediation.status.value}")

    plan_step = get_incident_step(plan_step_id)
    if not plan_step or plan_step.kind is not IncidentStepKind.REMEDIATION_PLAN:
        raise ValueError(f"Remediation plan step not found: {plan_step_id}")

    execution_payload = (plan_step.payload or {}).get("execution_payload")
    if not execution_payload:
        raise ValueError(f"Remediation plan step {plan_step_id} is missing execution_payload")

    acted_at = _now_iso()
    actor = user
    next_status = IncidentStatus.EXECUTING
    execution_step_id = f"step-{str(uuid.uuid4())[:8]}"
    analysis_payload = AnalyzeResultPayload(
        summary=(plan_step.payload or {}).get("summary", "Approved remediation plan"),
        decision=AnalyzeDecision.EXECUTE,
        remediation_plan=RemediationPlanPayload(
            summary=(plan_step.payload or {}).get("summary", "Approved remediation plan"),
            justification=(plan_step.payload or {}).get("justification", ""),
            risk_summary=(plan_step.payload or {}).get("risk_summary", ""),
            consequence_if_rejected=(plan_step.payload or {}).get("consequence_if_rejected", ""),
            execution_payload=ExecutionRequestPayload.model_validate(execution_payload),
        ),
    )
    next_input = ExecuteStepInput(
        status=IncidentStatus.EXECUTING.value,
        analysis=analysis_payload,
        workflow_cycle_count=int(incident.workflow_cycle_count),
    )
    queued_step = approve_remediation_and_start_execution(
        incident_id=incident_id,
        plan_step_id=plan_step_id,
        actor=actor.identifier,
        acted_at=acted_at,
        execution_input_payload=next_input,
        incident_updates=_incident_update_values(
            status=transition_incident(
                IncidentStatus.PENDING_APPROVAL,
                IncidentLifecycleEvent.REMEDIATION_APPROVED,
            ),
            last_step_summary=(plan_step.payload or {}).get("summary", "Remediation approved."),
            last_error="",
            remediation=IncidentRemediation(
                plan_step_id=plan_step_id,
                status=RemediationStatus.DISPATCHED,
                execution_step_id=execution_step_id,
            ),
        ),
        config=config,
        execution_step_id=execution_step_id,
    )
    if queued_step is None:
        raise ValueError(f"Incident {incident_id} approval transition was rejected as stale")

    _enqueue_step_message(
        incident_id,
        step_id=queued_step.step_id,
        status=next_status,
        attempt=1,
        dispatch_id=queued_step.dispatch_id,
        input_payload=next_input,
        config=config,
    )
    updated_incident = get_incident_detail(incident_id)
    if not updated_incident:
        raise ValueError(f"Incident not found after approval: {incident_id}")
    return updated_incident


def reject_remediation_plan(
    incident_id: str,
    *,
    plan_step_id: str,
    reason: str,
    user: AuthenticatedUser,
) -> IncidentDetail:
    incident = get_incident_detail(incident_id)
    if not incident:
        raise ValueError(f"Incident not found: {incident_id}")

    remediation = incident.remediation
    if incident.status is not IncidentStatus.PENDING_APPROVAL:
        raise ValueError(
            f"Incident {incident_id} is not awaiting approval: {incident.status.value}"
        )
    if remediation is None or remediation.plan_step_id != plan_step_id:
        raise ValueError("Remediation plan does not match the active proposal")
    if remediation.status is not RemediationStatus.PROPOSED:
        raise ValueError(f"Remediation plan is not pending approval: {remediation.status.value}")

    acted_at = _now_iso()
    actor = user
    updated = reject_remediation_and_escalate(
        incident_id=incident_id,
        plan_step_id=plan_step_id,
        actor=actor.identifier,
        acted_at=acted_at,
        reason=reason,
        incident_updates=_incident_update_values(
            status=transition_incident(
                IncidentStatus.PENDING_APPROVAL,
                IncidentLifecycleEvent.REMEDIATION_REJECTED,
            ),
            last_step_summary="Remediation rejected and escalated.",
            last_error=reason,
            remediation=IncidentRemediation(
                plan_step_id=plan_step_id,
                status=RemediationStatus.REJECTED,
                rejected_at=acted_at,
                rejected_by=actor.identifier,
                rejection_reason=reason,
            ),
        ),
    )
    if not updated:
        raise ValueError(f"Incident {incident_id} rejection transition was rejected as stale")
    updated_incident = get_incident_detail(incident_id)
    if not updated_incident:
        raise ValueError(f"Incident not found after rejection: {incident_id}")
    return updated_incident


def _validate_agent_result_message(message: dict[str, Any] | str) -> BaseAgentResultMessage:
    if isinstance(message, str):
        import json

        message = json.loads(message)

    status = IncidentStatus(message["status"])
    if status is IncidentStatus.ANALYZING:
        return AnalyzeAgentResultMessage.model_validate(message)
    if status is IncidentStatus.EXECUTING:
        return ExecuteAgentResultMessage.model_validate(message)
    if status is IncidentStatus.VERIFYING:
        return VerifyAgentResultMessage.model_validate(message)
    raise ValueError(f"Unsupported agent result status: {status.value}")


def queue_existing_step(
    incident_id: str,
    step_id: str,
    status: IncidentStatus,
    *,
    attempt: int,
    config=settings,
):
    step = get_incident_step(step_id)
    if not step:
        raise ValueError(f"Step not found for queue dispatch: {step_id}")
    if step.input_payload is None:
        raise ValueError(f"Step {step_id} is not runnable and cannot be queued")

    dispatch_id = f"dispatch-{uuid.uuid4().hex[:12]}"
    claimed_until = _lease_expiry(config.AGENT_STEP_LEASE_SECONDS)
    if not mark_step_and_attempt_dispatched(
        step,
        incident_id=incident_id,
        workflow_status=status.value,
        attempt=attempt,
        dispatch_id=dispatch_id,
        claimed_until=claimed_until,
        worker_message_id=None,
        expected_states=(
            IncidentStepState.PENDING,
            IncidentStepState.RETRY_SCHEDULED,
            IncidentStepState.QUEUED,
            IncidentStepState.IN_PROGRESS,
        ),
    ):
        raise ValueError(
            f"Failed to mark step {step_id} as dispatched for attempt {attempt} and dispatch {dispatch_id}"
        )
    message_id = enqueue_agent_work(
        incident_id,
        step_id,
        status,
        attempt=attempt,
        dispatch_id=dispatch_id,
        input_payload=step.input_payload.model_dump(mode="json", exclude_none=True),
        config=config,
    )
    update_incident_step(step_id, worker_message_id=message_id)
    update_incident_step_attempt(step_id, attempt, worker_message_id=message_id)
