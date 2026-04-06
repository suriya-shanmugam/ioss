import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from typing import Any

from boto3.dynamodb.conditions import Attr
from ioss_common.workflow import (
    AgentResultStatus,
    AnalyzeAgentResultMessage,
    AnalyzeDecision,
    AnalyzeStepInput,
    BaseAgentResultMessage,
    ExecuteAgentResultMessage,
    ExecuteDecision,
    ExecuteStepInput,
    IncidentStatus,
    VerifyAgentResultMessage,
    VerifyDecision,
    VerifyStepInput,
)

from app.config import settings
from app.models import (
    GrafanaWebhook,
    IncidentDetail,
    IncidentStepActorType,
    IncidentStepKind,
    IncidentStepState,
    RemediationStatus,
)
from app.repositories.incident_step_attempts import (
    build_incident_step_attempt_item,
    update_incident_step_attempt,
)
from app.repositories.incident_steps import (
    build_incident_step_item,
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
    build_incident_step_attempt_put_transaction,
    build_incident_step_put_transaction,
    build_incident_update_transaction,
    build_mark_step_and_attempt_completed_transact_items,
    build_mark_step_and_attempt_failed_transact_items,
    build_mark_step_and_attempt_retry_scheduled_transact_items,
    mark_step_and_attempt_dispatched,
    mark_step_and_attempt_in_progress,
    transact_write_items,
)
from app.services.agent_queue_service import enqueue_agent_work
from app.services.incident_lifecycle_state_machine import (
    IncidentLifecycleEvent,
    analyze_decision_event,
    execute_decision_event,
    step_kind_for_runnable_status,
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


def _actor_identifier(user: dict[str, Any]) -> str:
    return (
        user.get("username")
        or user.get("email")
        or user.get("name")
        or user.get("sub")
        or "unknown"
    )


def _retry_time(seconds: int = 60) -> str:
    return (
        (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")
    )


def _lease_expiry(seconds: int) -> str:
    return (
        (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")
    )


def _serialize_message_payload(payload: Any) -> dict[str, Any]:
    if hasattr(payload, "model_dump"):
        return payload.model_dump(mode="json", exclude_none=True)
    return payload


def _incident_update_values(
    *,
    status: IncidentStatus | None = None,
    workflow_cycle_count: int | None = None,
    last_step_summary: str | None = None,
    resolution_summary: str | None = None,
    last_error: str | None = None,
    remediation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    updates: dict[str, Any] = {"updated_at": _now_iso()}
    if status is not None:
        updates["status"] = status.value if isinstance(status, IncidentStatus) else status
    if workflow_cycle_count is not None:
        updates["workflow_cycle_count"] = workflow_cycle_count
    if last_step_summary is not None:
        updates["last_step_summary"] = last_step_summary
    if resolution_summary is not None:
        updates["resolution_summary"] = resolution_summary
    if last_error is not None:
        updates["last_error"] = last_error
    if remediation is not None:
        updates["remediation"] = remediation
    return updates


def _build_new_queued_step_artifacts(
    incident_id: str,
    *,
    status: IncidentStatus,
    input_payload: Any,
    config=settings,
    step_id: str | None = None,
    actor_type: IncidentStepActorType = IncidentStepActorType.AGENT,
) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
    created_at = _now_iso()
    dispatch_id = f"dispatch-{uuid.uuid4().hex[:12]}"
    claimed_until = _lease_expiry(config.AGENT_STEP_LEASE_SECONDS)
    next_step_id = step_id or f"step-{str(uuid.uuid4())[:8]}"
    serialized_input_payload = _serialize_message_payload(input_payload)
    step_item = build_incident_step_item(
        incident_id,
        step_id=next_step_id,
        kind=step_kind_for_runnable_status(status),
        actor_type=actor_type,
        state=IncidentStepState.QUEUED,
        attempt=1,
        input_payload=serialized_input_payload,
        claimed_until=claimed_until,
        dispatch_id=dispatch_id,
        created_at=created_at,
        updated_at=created_at,
    )
    attempt_item = build_incident_step_attempt_item(
        step_id=next_step_id,
        attempt=1,
        incident_id=incident_id,
        dispatch_id=dispatch_id,
        workflow_status=status.value,
        step_state=IncidentStepState.QUEUED,
        input_payload=serialized_input_payload,
        worker_message_id=None,
        claimed_until=claimed_until,
        created_at=created_at,
        updated_at=created_at,
    )
    return next_step_id, dispatch_id, step_item, attempt_item


def _enqueue_step_message(
    incident_id: str,
    *,
    step_id: str,
    status: IncidentStatus,
    attempt: int,
    dispatch_id: str,
    input_payload: Any,
    config=settings,
) -> str:
    message_id = enqueue_agent_work(
        incident_id,
        step_id,
        status,
        attempt=attempt,
        dispatch_id=dispatch_id,
        input_payload=_serialize_message_payload(input_payload),
        config=config,
    )
    update_incident_step(step_id, worker_message_id=message_id)
    update_incident_step_attempt(step_id, attempt, worker_message_id=message_id)
    return message_id


def _apply_atomic_incident_transition(
    transact_items: list[dict[str, Any]],
) -> bool:
    if not transact_write_items(transact_items):
        return False
    return True


def _complete_step_and_update_incident_atomically(
    *,
    incident_id: str,
    current_status: IncidentStatus,
    step_id: str,
    attempt: int,
    dispatch_id: str,
    result_payload: dict[str, Any] | None,
    result_status: str,
    incident_updates: dict[str, Any],
) -> bool:
    transact_items = build_mark_step_and_attempt_completed_transact_items(
        step_id,
        attempt=attempt,
        dispatch_id=dispatch_id,
        result_payload=result_payload,
        result_status=result_status,
    )
    transact_items.append(
        build_incident_update_transaction(
            incident_id=incident_id,
            set_values=incident_updates,
            condition_expression=Attr("status").eq(current_status.value),
        )
    )
    return _apply_atomic_incident_transition(transact_items)


def _complete_step_and_create_history_step_atomically(
    *,
    incident_id: str,
    current_status: IncidentStatus,
    step_id: str,
    attempt: int,
    dispatch_id: str,
    result_payload: dict[str, Any] | None,
    result_status: str,
    history_step_item: dict[str, Any],
    incident_updates: dict[str, Any],
) -> bool:
    transact_items = build_mark_step_and_attempt_completed_transact_items(
        step_id,
        attempt=attempt,
        dispatch_id=dispatch_id,
        result_payload=result_payload,
        result_status=result_status,
    )
    transact_items.append(
        build_incident_step_put_transaction(
            history_step_item,
            condition_expression=Attr("step_id").not_exists(),
        )
    )
    transact_items.append(
        build_incident_update_transaction(
            incident_id=incident_id,
            set_values=incident_updates,
            condition_expression=Attr("status").eq(current_status.value),
        )
    )
    return _apply_atomic_incident_transition(transact_items)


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
    incident_updates: dict[str, Any],
    config=settings,
) -> tuple[str, str] | None:
    next_step_id, next_dispatch_id, step_item, attempt_item = _build_new_queued_step_artifacts(
        incident_id,
        status=next_status,
        input_payload=next_input_payload,
        config=config,
    )
    transact_items = build_mark_step_and_attempt_completed_transact_items(
        step_id,
        attempt=attempt,
        dispatch_id=dispatch_id,
        result_payload=result_payload,
        result_status=result_status,
    )
    transact_items.extend(
        [
            build_incident_step_put_transaction(
                step_item,
                condition_expression=Attr("step_id").not_exists(),
            ),
            build_incident_step_attempt_put_transaction(
                attempt_item,
                condition_expression=Attr("step_id").not_exists() & Attr("attempt").not_exists(),
            ),
            build_incident_update_transaction(
                incident_id=incident_id,
                set_values=incident_updates,
                condition_expression=Attr("status").eq(current_status.value),
            ),
        ]
    )
    if not _apply_atomic_incident_transition(transact_items):
        return None
    return next_step_id, next_dispatch_id


def _create_history_step_item(
    incident_id: str,
    *,
    kind: IncidentStepKind,
    actor_type: IncidentStepActorType,
    payload: dict[str, Any],
    step_id: str | None = None,
) -> dict[str, Any]:
    created_at = _now_iso()
    return build_incident_step_item(
        incident_id,
        step_id=step_id or f"step-{str(uuid.uuid4())[:8]}",
        kind=kind,
        actor_type=actor_type,
        state=IncidentStepState.COMPLETED,
        payload=payload,
        created_at=created_at,
        updated_at=created_at,
    )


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
    result_payload = (
        message.result_payload.model_dump(mode="json", exclude_none=True)
        if message.result_payload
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
        retryable = bool(error_payload and error_payload.get("retryable"))
        if retryable and step.attempt < step.max_attempts:
            next_attempt = step.attempt + 1
            updated = transact_write_items(
                build_mark_step_and_attempt_retry_scheduled_transact_items(
                    step_id,
                    attempt=attempt,
                    dispatch_id=dispatch_id,
                    next_attempt=next_attempt,
                    next_run_at=_retry_time(settings.AGENT_STEP_RETRY_DELAY_SECONDS),
                    error_payload=error_payload,
                    result_status=result_status.value,
                )
                + [
                    build_incident_update_transaction(
                        incident_id=incident_id,
                        set_values=_incident_update_values(
                            last_error=error_payload.get("message", "Agent step failed"),
                        ),
                        condition_expression=Attr("status").eq(current_status.value),
                    )
                ]
            )
            if not updated:
                return AgentResultProcessingResult(
                    AgentResultProcessingOutcome.STALE_DUPLICATE,
                    "retry_schedule_transition_rejected",
                )
            return AgentResultProcessingResult(AgentResultProcessingOutcome.APPLIED)

        if not transact_write_items(
            build_mark_step_and_attempt_failed_transact_items(
                step_id,
                attempt=attempt,
                dispatch_id=dispatch_id,
                error_payload=error_payload,
                result_status=result_status.value,
            )
            + [
                build_incident_update_transaction(
                    incident_id=incident_id,
                    set_values=_incident_update_values(
                        status=transition_incident(
                            status, IncidentLifecycleEvent.AGENT_STEP_FAILED
                        ),
                        last_error=(error_payload or {}).get("message", "Agent step failed"),
                    ),
                    condition_expression=Attr("status").eq(current_status.value),
                )
            ]
        ):
            return AgentResultProcessingResult(
                AgentResultProcessingOutcome.STALE_DUPLICATE,
                "failed_transition_rejected",
            )
        return AgentResultProcessingResult(AgentResultProcessingOutcome.APPLIED)

    summary = message.result_payload.summary if message.result_payload else ""
    if current_status is IncidentStatus.ANALYZING:
        decision = message.result_payload.decision if message.result_payload else None
        next_status = transition_incident(current_status, analyze_decision_event(decision))
        if decision is AnalyzeDecision.EXECUTE:
            remediation_step_item = _create_history_step_item(
                incident_id,
                kind=IncidentStepKind.REMEDIATION_PLAN,
                actor_type=IncidentStepActorType.AGENT,
                payload=_remediation_plan_payload(message.result_payload),
            )
            if not _complete_step_and_create_history_step_atomically(
                incident_id=incident_id,
                current_status=current_status,
                step_id=step_id,
                attempt=attempt,
                dispatch_id=dispatch_id,
                result_payload=result_payload,
                result_status=result_status.value,
                history_step_item=remediation_step_item,
                incident_updates=_incident_update_values(
                    status=next_status,
                    last_step_summary=summary,
                    last_error="",
                    remediation={
                        "plan_step_id": remediation_step_item["step_id"],
                        "status": RemediationStatus.PROPOSED.value,
                        "approved_at": None,
                        "approved_by": None,
                        "rejected_at": None,
                        "rejected_by": None,
                        "rejection_reason": None,
                        "execution_step_id": None,
                        "failure_reason": None,
                    },
                ),
            ):
                return AgentResultProcessingResult(
                    AgentResultProcessingOutcome.STALE_DUPLICATE,
                    "completed_transition_rejected",
                )
        elif decision is AnalyzeDecision.RESOLVE:
            if not _complete_step_and_update_incident_atomically(
                incident_id=incident_id,
                current_status=current_status,
                step_id=step_id,
                attempt=attempt,
                dispatch_id=dispatch_id,
                result_payload=result_payload,
                result_status=result_status.value,
                incident_updates=_incident_update_values(
                    status=next_status,
                    last_step_summary=summary,
                    resolution_summary=summary,
                    last_error="",
                ),
            ):
                return AgentResultProcessingResult(
                    AgentResultProcessingOutcome.STALE_DUPLICATE,
                    "completed_transition_rejected",
                )
        elif decision is AnalyzeDecision.ESCALATE:
            if not _complete_step_and_update_incident_atomically(
                incident_id=incident_id,
                current_status=current_status,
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
                return AgentResultProcessingResult(
                    AgentResultProcessingOutcome.STALE_DUPLICATE,
                    "completed_transition_rejected",
                )
        return AgentResultProcessingResult(AgentResultProcessingOutcome.APPLIED)

    if current_status is IncidentStatus.EXECUTING:
        decision = message.result_payload.decision if message.result_payload else None
        next_status = transition_incident(current_status, execute_decision_event(decision))
        if decision is ExecuteDecision.ESCALATE:
            if not _complete_step_and_update_incident_atomically(
                incident_id=incident_id,
                current_status=current_status,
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
                return AgentResultProcessingResult(
                    AgentResultProcessingOutcome.STALE_DUPLICATE,
                    "completed_transition_rejected",
                )
            return AgentResultProcessingResult(AgentResultProcessingOutcome.APPLIED)

        next_input = VerifyStepInput(
            status=next_status.value,
            execution=message.result_payload,
            workflow_cycle_count=int(incident.workflow_cycle_count),
        )
        queued_step = _complete_step_and_queue_followup_atomically(
            incident_id=incident_id,
            current_status=current_status,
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
            return AgentResultProcessingResult(
                AgentResultProcessingOutcome.STALE_DUPLICATE,
                "completed_transition_rejected",
            )
        next_step_id, next_dispatch_id = queued_step
        _enqueue_step_message(
            incident_id,
            step_id=next_step_id,
            status=next_status,
            attempt=1,
            dispatch_id=next_dispatch_id,
            input_payload=next_input,
            config=settings,
        )
        return AgentResultProcessingResult(AgentResultProcessingOutcome.APPLIED)

    if current_status is IncidentStatus.VERIFYING:
        decision = message.result_payload.decision if message.result_payload else None
        verify_transition = verify_transition_for_decision(
            decision,
            workflow_cycle_count=int(incident.workflow_cycle_count),
            max_analysis_cycles=MAX_ANALYSIS_CYCLES,
        )
        if decision is VerifyDecision.RESOLVE:
            if not _complete_step_and_update_incident_atomically(
                incident_id=incident_id,
                current_status=current_status,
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
                return AgentResultProcessingResult(
                    AgentResultProcessingOutcome.STALE_DUPLICATE,
                    "completed_transition_rejected",
                )
        elif decision is VerifyDecision.REANALYZE:
            next_cycle_count = verify_transition.next_workflow_cycle_count
            if verify_transition.cycle_limit_reached:
                if not _complete_step_and_update_incident_atomically(
                    incident_id=incident_id,
                    current_status=current_status,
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
                    return AgentResultProcessingResult(
                        AgentResultProcessingOutcome.STALE_DUPLICATE,
                        "completed_transition_rejected",
                    )
                return AgentResultProcessingResult(AgentResultProcessingOutcome.APPLIED)
            next_input = AnalyzeStepInput(
                status=verify_transition.next_status.value,
                alert={
                    "workflow_cycle_count": next_cycle_count,
                    "verification": result_payload,
                },
                workflow_cycle_count=next_cycle_count,
                trigger_reason="verification_reanalyze",
            )
            queued_step = _complete_step_and_queue_followup_atomically(
                incident_id=incident_id,
                current_status=current_status,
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
                return AgentResultProcessingResult(
                    AgentResultProcessingOutcome.STALE_DUPLICATE,
                    "completed_transition_rejected",
                )
            next_step_id, next_dispatch_id = queued_step
            _enqueue_step_message(
                incident_id,
                step_id=next_step_id,
                status=verify_transition.next_status,
                attempt=1,
                dispatch_id=next_dispatch_id,
                input_payload=next_input,
                config=settings,
            )
        elif decision is VerifyDecision.ESCALATE:
            if not _complete_step_and_update_incident_atomically(
                incident_id=incident_id,
                current_status=current_status,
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
                return AgentResultProcessingResult(
                    AgentResultProcessingOutcome.STALE_DUPLICATE,
                    "completed_transition_rejected",
                )
        return AgentResultProcessingResult(AgentResultProcessingOutcome.APPLIED)

    raise ValueError(f"Unsupported incident status for result processing: {status}")


def approve_remediation_plan(
    incident_id: str,
    *,
    plan_step_id: str,
    user: dict[str, Any],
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
    actor = _actor_identifier(user)
    next_status = IncidentStatus.EXECUTING
    next_input = ExecuteStepInput(
        status=next_status.value,
        analysis={
            "summary": (plan_step.payload or {}).get("summary", "Approved remediation plan"),
            "decision": AnalyzeDecision.EXECUTE.value,
            "remediation_plan": {
                "summary": (plan_step.payload or {}).get("summary", "Approved remediation plan"),
                "justification": (plan_step.payload or {}).get("justification", ""),
                "risk_summary": (plan_step.payload or {}).get("risk_summary", ""),
                "consequence_if_rejected": (plan_step.payload or {}).get(
                    "consequence_if_rejected", ""
                ),
                "execution_payload": execution_payload,
            },
        },
        workflow_cycle_count=int(incident.workflow_cycle_count),
    )
    approval_step_item = _create_history_step_item(
        incident_id,
        kind=IncidentStepKind.APPROVAL,
        actor_type=IncidentStepActorType.HUMAN,
        payload={
            "decision": "approved",
            "plan_step_id": plan_step_id,
            "actor": actor,
            "acted_at": acted_at,
        },
    )
    execution_step_id, execution_dispatch_id, execution_step_item, execution_attempt_item = (
        _build_new_queued_step_artifacts(
            incident_id,
            status=next_status,
            input_payload=next_input,
            config=config,
        )
    )
    approval_condition = (
        Attr("status").eq(IncidentStatus.PENDING_APPROVAL.value)
        & Attr("remediation.plan_step_id").eq(plan_step_id)
        & Attr("remediation.status").eq(RemediationStatus.PROPOSED.value)
    )
    updated = transact_write_items(
        [
            build_incident_step_put_transaction(
                approval_step_item,
                condition_expression=Attr("step_id").not_exists(),
            ),
            build_incident_step_put_transaction(
                execution_step_item,
                condition_expression=Attr("step_id").not_exists(),
            ),
            build_incident_step_attempt_put_transaction(
                execution_attempt_item,
                condition_expression=Attr("step_id").not_exists() & Attr("attempt").not_exists(),
            ),
            build_incident_update_transaction(
                incident_id=incident_id,
                set_values=_incident_update_values(
                    status=transition_incident(
                        IncidentStatus.PENDING_APPROVAL,
                        IncidentLifecycleEvent.REMEDIATION_APPROVED,
                    ),
                    last_step_summary=(plan_step.payload or {}).get(
                        "summary", "Remediation approved."
                    ),
                    last_error="",
                    remediation={
                        "plan_step_id": plan_step_id,
                        "status": RemediationStatus.DISPATCHED.value,
                        "approved_at": acted_at,
                        "approved_by": actor,
                        "rejected_at": None,
                        "rejected_by": None,
                        "rejection_reason": None,
                        "execution_step_id": execution_step_id,
                        "failure_reason": None,
                    },
                ),
                condition_expression=approval_condition,
            ),
        ]
    )
    if not updated:
        raise ValueError(f"Incident {incident_id} approval transition was rejected as stale")

    _enqueue_step_message(
        incident_id,
        step_id=execution_step_id,
        status=next_status,
        attempt=1,
        dispatch_id=execution_dispatch_id,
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
    user: dict[str, Any],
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
    actor = _actor_identifier(user)
    rejection_condition = (
        Attr("status").eq(IncidentStatus.PENDING_APPROVAL.value)
        & Attr("remediation.plan_step_id").eq(plan_step_id)
        & Attr("remediation.status").eq(RemediationStatus.PROPOSED.value)
    )
    updated = transact_write_items(
        [
            build_incident_step_put_transaction(
                _create_history_step_item(
                    incident_id,
                    kind=IncidentStepKind.APPROVAL,
                    actor_type=IncidentStepActorType.HUMAN,
                    payload={
                        "decision": "rejected",
                        "plan_step_id": plan_step_id,
                        "reason": reason,
                        "actor": actor,
                        "acted_at": acted_at,
                    },
                ),
                condition_expression=Attr("step_id").not_exists(),
            ),
            build_incident_step_put_transaction(
                _create_history_step_item(
                    incident_id,
                    kind=IncidentStepKind.ESCALATION,
                    actor_type=IncidentStepActorType.SYSTEM,
                    payload={
                        "reason": "remediation_rejected",
                        "plan_step_id": plan_step_id,
                        "rejection_reason": reason,
                    },
                ),
                condition_expression=Attr("step_id").not_exists(),
            ),
            build_incident_update_transaction(
                incident_id=incident_id,
                set_values=_incident_update_values(
                    status=transition_incident(
                        IncidentStatus.PENDING_APPROVAL,
                        IncidentLifecycleEvent.REMEDIATION_REJECTED,
                    ),
                    last_step_summary="Remediation rejected and escalated.",
                    last_error=reason,
                    remediation={
                        "plan_step_id": plan_step_id,
                        "status": RemediationStatus.REJECTED.value,
                        "approved_at": None,
                        "approved_by": None,
                        "rejected_at": acted_at,
                        "rejected_by": actor,
                        "rejection_reason": reason,
                        "execution_step_id": None,
                        "failure_reason": None,
                    },
                ),
                condition_expression=rejection_condition,
            ),
        ]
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


def _create_and_queue_followup_step(
    incident_id: str,
    status: IncidentStatus,
    input_payload: Any,
    *,
    last_step_summary: str,
    workflow_cycle_count: int | None = None,
):
    step_id = create_incident_step(
        incident_id,
        kind=step_kind_for_runnable_status(status),
        actor_type=IncidentStepActorType.AGENT,
        input_payload=input_payload,
    )
    queue_existing_step(
        incident_id,
        step_id,
        status,
        attempt=1,
        config=settings,
    )
    update_incident_status(
        incident_id,
        status=status,
        workflow_cycle_count=workflow_cycle_count,
        last_step_summary=last_step_summary,
        last_error="",
    )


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
