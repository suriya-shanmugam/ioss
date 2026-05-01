import json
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
    IncidentStatus,
    StepInputPayload,
    VerifyAgentResultMessage,
    VerifyDecision,
    VerifyResultPayload,
    VerifyStepInput,
)
from opentelemetry import trace
from opentelemetry.propagate import extract

from app.config import settings
from app.models import (
    ActionItem,
    GrafanaWebhook,
    IncidentDetail,
    IncidentRemediation,
    IncidentStepActorType,
    IncidentStepKind,
    IncidentStepState,
    IncidentWorkflowUpdate,
)
from app.repositories.incident_steps import (
    create_incident_step,
    get_incident_step,
)
from app.repositories.incidents import (
    create_incident_in_db,
    find_active_incident_by_fingerprint,
    get_incident_detail,
    update_incident_status,
)
from app.repositories.workflow_transaction_repository import (
    complete_step_and_queue_followup,
    complete_step_and_update_incident,
    fail_step_and_transition_incident,
    mark_step_and_attempt_dispatched,
    mark_step_and_attempt_in_progress,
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
tracer = trace.get_tracer(__name__)


class AgentResultProcessingOutcome(StrEnum):
    APPLIED = "applied"
    STALE_DUPLICATE = "stale_duplicate"
    INVALID = "invalid"


class AgentResultProcessingReason(StrEnum):
    INCIDENT_NOT_FOUND = "incident_not_found"
    STEP_NOT_FOUND = "step_not_found"
    STEP_INCIDENT_MISMATCH = "step_incident_mismatch"
    OLDER_ATTEMPT = "older_attempt"
    FUTURE_ATTEMPT = "future_attempt"
    DISPATCH_MISMATCH = "dispatch_mismatch"
    TERMINAL_STEP_STATE = "terminal_step_state"
    INCIDENT_STATUS_MISMATCH_ACTIVE_STEP = "incident_status_mismatch_active_step"
    INCIDENT_STATUS_MISMATCH_STALE = "incident_status_mismatch_stale"
    NON_RUNNABLE_STEP_STATE = "non_runnable_step_state"
    IN_PROGRESS_TRANSITION_REJECTED = "in_progress_transition_rejected"
    RUNNABLE_STEP_MISSING_ATTEMPT_METADATA = "runnable_step_missing_attempt_metadata"
    RETRY_SCHEDULE_TRANSITION_REJECTED = "retry_schedule_transition_rejected"
    FAILED_TRANSITION_REJECTED = "failed_transition_rejected"
    COMPLETED_TRANSITION_REJECTED = "completed_transition_rejected"


@dataclass(frozen=True)
class AgentResultProcessingResult:
    outcome: AgentResultProcessingOutcome
    reason: AgentResultProcessingReason | None = None
    detail: str | None = None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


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
    actions: list[ActionItem] | None = None,
    remediation: IncidentRemediation | None = None,
) -> IncidentWorkflowUpdate:
    return IncidentWorkflowUpdate(
        updated_at=_now_iso(),
        status=status,
        workflow_cycle_count=workflow_cycle_count,
        last_step_summary=last_step_summary,
        resolution_summary=resolution_summary,
        last_error=last_error,
        actions=actions,
        remediation=remediation,
    )


def _truncate_text(text: str, max_length: int = 240) -> str:
    normalized = " ".join(str(text).split())
    if len(normalized) <= max_length:
        return normalized
    return normalized[: max_length - 3] + "..."


def _summarize_action_target(args: dict[str, Any]) -> str | None:
    resource = args.get("resource")
    if isinstance(resource, dict):
        metadata = resource.get("metadata") or {}
        kind = resource.get("kind")
        name = metadata.get("name")
        namespace = metadata.get("namespace")
        if kind and name:
            target = f"{kind}/{name}"
            if namespace:
                target += f" -n {namespace}"
            return target

    kind = args.get("kind")
    name = args.get("name")
    namespace = args.get("namespace")
    if kind and name:
        target = f"{kind}/{name}"
        if namespace:
            target += f" -n {namespace}"
        return target

    label_selector = args.get("labelSelector")
    if kind and namespace and label_selector:
        return f"{kind} -n {namespace} labelSelector={label_selector}"
    if namespace and label_selector:
        return f"-n {namespace} labelSelector={label_selector}"
    return None


def _format_action_command(entry: dict[str, Any]) -> str:
    tool = entry.get("tool") or "unknown-tool"
    args = entry.get("args")
    if isinstance(args, dict):
        target = _summarize_action_target(args)
        if target:
            return f"{tool} {target}"
        return f"{tool} {_truncate_text(json.dumps(args, sort_keys=True, default=str), 180)}"
    return tool


def _format_action_result(entry: dict[str, Any]) -> str:
    result = entry.get("result")
    if not isinstance(result, dict):
        return "Completed successfully"

    if result.get("blocked_by_policy"):
        return "Blocked by policy"

    error = result.get("error")
    if error:
        return _truncate_text(error)

    if result.get("isError"):
        return "Tool returned an error"

    content = result.get("content")
    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict) and item.get("text"):
                return _truncate_text(item["text"])

    return "Completed successfully"


def _normalize_action_timestamp(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


def _build_execution_actions(payload: ExecuteResultPayload) -> list[ActionItem]:
    data = payload.data or {}
    ledger = data.get("execution_ledger") or {}
    entries = ledger.get("entries") or []
    actions: list[ActionItem] = []

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        explanation = entry.get("insight")
        if explanation is not None:
            explanation = _truncate_text(explanation)
        else:
            explanation = "Execution workflow step"

        actions.append(
            ActionItem(
                command=_format_action_command(entry),
                explanation=explanation,
                result=_format_action_result(entry),
                timestamp=_normalize_action_timestamp(entry.get("created_at")),
            )
        )

    return actions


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
    return message_id


def _applied_result() -> AgentResultProcessingResult:
    return AgentResultProcessingResult(AgentResultProcessingOutcome.APPLIED)


def _rejected_result(reason: AgentResultProcessingReason) -> AgentResultProcessingResult:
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
    langfuse_trace_id: str | None,
    langfuse_trace_url: str | None,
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
            langfuse_trace_id=langfuse_trace_id,
            langfuse_trace_url=langfuse_trace_url,
            incident_updates=_incident_update_values(
                last_error=error_message,
            ),
        )
        if not updated:
            return _rejected_result(AgentResultProcessingReason.RETRY_SCHEDULE_TRANSITION_REJECTED)
        return _applied_result()

    if not fail_step_and_transition_incident(
        incident_id=incident_id,
        current_status=current_status,
        step_id=step_id,
        attempt=attempt,
        dispatch_id=dispatch_id,
        error_payload=error_payload,
        result_status=result_status.value,
        langfuse_trace_id=langfuse_trace_id,
        langfuse_trace_url=langfuse_trace_url,
        incident_updates=_incident_update_values(
            status=transition_incident(current_status, IncidentLifecycleEvent.AGENT_STEP_FAILED),
            last_error=error_message,
        ),
    ):
        return _rejected_result(AgentResultProcessingReason.FAILED_TRANSITION_REJECTED)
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
    langfuse_trace_id: str | None,
    langfuse_trace_url: str | None,
    message: AnalyzeAgentResultMessage,
) -> AgentResultProcessingResult:
    with tracer.start_as_current_span(
        "handle_analyzing_result",
        attributes={
            "incident.id": incident_id,
            "step.id": step_id,
            "step.attempt": attempt,
            "dispatch.id": dispatch_id,
        },
    ) as span:
        payload = _require_result_payload(message.result_payload)
        if not isinstance(payload, AnalyzeResultPayload):
            raise ValueError("Analyze result message had unexpected payload type")
        summary = payload.summary
        decision = payload.decision
        next_status = transition_incident(incident.status, analyze_decision_event(decision))
        span.set_attribute("incident.decision", decision.value)
        span.set_attribute("incident.next_status", next_status.value)
        if decision is AnalyzeDecision.EXECUTE:
            if payload.diagnosis_context is None:
                raise ValueError("Analyze execute result is missing diagnosis_context")
            next_input = ExecuteStepInput(
                status=IncidentStatus.EXECUTING.value,
                diagnosis_context=payload.diagnosis_context,
                workflow_cycle_count=int(incident.workflow_cycle_count),
            )
            queued_step = complete_step_and_queue_followup(
                incident_id=incident_id,
                current_status=incident.status,
                step_id=step_id,
                attempt=attempt,
                dispatch_id=dispatch_id,
                result_payload=result_payload,
                result_status=result_status.value,
                langfuse_trace_id=langfuse_trace_id,
                langfuse_trace_url=langfuse_trace_url,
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
                return _rejected_result(AgentResultProcessingReason.COMPLETED_TRANSITION_REJECTED)
            span.set_attribute("next_step.id", queued_step.step_id)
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

        if not complete_step_and_update_incident(
            incident_id=incident_id,
            current_status=incident.status,
            step_id=step_id,
            attempt=attempt,
            dispatch_id=dispatch_id,
            result_payload=result_payload,
            result_status=result_status.value,
            langfuse_trace_id=langfuse_trace_id,
            langfuse_trace_url=langfuse_trace_url,
            incident_updates=_incident_update_values(
                status=next_status,
                last_step_summary=summary,
                resolution_summary=summary if decision is AnalyzeDecision.RESOLVE else None,
                last_error="",
            ),
        ):
            return _rejected_result(AgentResultProcessingReason.COMPLETED_TRANSITION_REJECTED)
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
    langfuse_trace_id: str | None,
    langfuse_trace_url: str | None,
    message: ExecuteAgentResultMessage,
) -> AgentResultProcessingResult:
    with tracer.start_as_current_span(
        "handle_executing_result",
        attributes={
            "incident.id": incident_id,
            "step.id": step_id,
            "step.attempt": attempt,
            "dispatch.id": dispatch_id,
        },
    ) as span:
        payload = _require_result_payload(message.result_payload)
        if not isinstance(payload, ExecuteResultPayload):
            raise ValueError("Execute result message had unexpected payload type")
        summary = payload.summary
        decision = payload.decision
        actions = _build_execution_actions(payload)
        next_status = transition_incident(incident.status, execute_decision_event(decision))
        span.set_attribute("incident.decision", decision.value)
        span.set_attribute("incident.next_status", next_status.value)
        if decision is ExecuteDecision.ESCALATE:
            if not complete_step_and_update_incident(
                incident_id=incident_id,
                current_status=incident.status,
                step_id=step_id,
                attempt=attempt,
                dispatch_id=dispatch_id,
                result_payload=result_payload,
                result_status=result_status.value,
                langfuse_trace_id=langfuse_trace_id,
                langfuse_trace_url=langfuse_trace_url,
                incident_updates=_incident_update_values(
                    status=next_status,
                    last_step_summary=summary,
                    last_error="",
                    actions=actions,
                ),
            ):
                return _rejected_result(AgentResultProcessingReason.COMPLETED_TRANSITION_REJECTED)
            return _applied_result()

        next_input = VerifyStepInput(
            status=IncidentStatus.VERIFYING.value,
            execution=payload,
            workflow_cycle_count=int(incident.workflow_cycle_count),
        )
        queued_step = complete_step_and_queue_followup(
            incident_id=incident_id,
            current_status=incident.status,
            step_id=step_id,
            attempt=attempt,
            dispatch_id=dispatch_id,
            result_payload=result_payload,
            result_status=result_status.value,
            langfuse_trace_id=langfuse_trace_id,
            langfuse_trace_url=langfuse_trace_url,
            next_status=next_status,
            next_input_payload=next_input,
            incident_updates=_incident_update_values(
                status=next_status,
                last_step_summary=summary,
                last_error="",
                actions=actions,
            ),
            config=settings,
        )
        if queued_step is None:
            return _rejected_result(AgentResultProcessingReason.COMPLETED_TRANSITION_REJECTED)
        span.set_attribute("next_step.id", queued_step.step_id)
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
    langfuse_trace_id: str | None,
    langfuse_trace_url: str | None,
    message: VerifyAgentResultMessage,
) -> AgentResultProcessingResult:
    with tracer.start_as_current_span(
        "handle_verifying_result",
        attributes={
            "incident.id": incident_id,
            "step.id": step_id,
            "step.attempt": attempt,
            "dispatch.id": dispatch_id,
        },
    ) as span:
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
        span.set_attribute("incident.decision", decision.value)
        span.set_attribute("incident.next_status", verify_transition.next_status.value)
        if decision is VerifyDecision.RESOLVE:
            if not complete_step_and_update_incident(
                incident_id=incident_id,
                current_status=incident.status,
                step_id=step_id,
                attempt=attempt,
                dispatch_id=dispatch_id,
                result_payload=result_payload,
                result_status=result_status.value,
                langfuse_trace_id=langfuse_trace_id,
                langfuse_trace_url=langfuse_trace_url,
                incident_updates=_incident_update_values(
                    status=verify_transition.next_status,
                    last_step_summary=summary,
                    resolution_summary=summary,
                    last_error="",
                ),
            ):
                return _rejected_result(AgentResultProcessingReason.COMPLETED_TRANSITION_REJECTED)
            return _applied_result()

        if decision is VerifyDecision.REANALYZE:
            next_cycle_count = verify_transition.next_workflow_cycle_count
            span.set_attribute("incident.workflow_cycle_count", next_cycle_count)
            if verify_transition.cycle_limit_reached:
                span.set_attribute("incident.cycle_limit_reached", True)
                if not complete_step_and_update_incident(
                    incident_id=incident_id,
                    current_status=incident.status,
                    step_id=step_id,
                    attempt=attempt,
                    dispatch_id=dispatch_id,
                    result_payload=result_payload,
                    result_status=result_status.value,
                    langfuse_trace_id=langfuse_trace_id,
                    langfuse_trace_url=langfuse_trace_url,
                    incident_updates=_incident_update_values(
                        status=verify_transition.next_status,
                        workflow_cycle_count=next_cycle_count,
                        last_step_summary=summary,
                        last_error=(
                            f"Reached maximum analysis cycles ({MAX_ANALYSIS_CYCLES}) without resolution."
                        ),
                    ),
                ):
                    return _rejected_result(
                        AgentResultProcessingReason.COMPLETED_TRANSITION_REJECTED
                    )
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
            queued_step = complete_step_and_queue_followup(
                incident_id=incident_id,
                current_status=incident.status,
                step_id=step_id,
                attempt=attempt,
                dispatch_id=dispatch_id,
                result_payload=result_payload,
                result_status=result_status.value,
                langfuse_trace_id=langfuse_trace_id,
                langfuse_trace_url=langfuse_trace_url,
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
                return _rejected_result(AgentResultProcessingReason.COMPLETED_TRANSITION_REJECTED)
            span.set_attribute("next_step.id", queued_step.step_id)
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

        if not complete_step_and_update_incident(
            incident_id=incident_id,
            current_status=incident.status,
            step_id=step_id,
            attempt=attempt,
            dispatch_id=dispatch_id,
            result_payload=result_payload,
            result_status=result_status.value,
            langfuse_trace_id=langfuse_trace_id,
            langfuse_trace_url=langfuse_trace_url,
            incident_updates=_incident_update_values(
                status=verify_transition.next_status,
                last_step_summary=summary,
                last_error="",
            ),
        ):
            return _rejected_result(AgentResultProcessingReason.COMPLETED_TRANSITION_REJECTED)
        return _applied_result()


def enqueue_incident_for_analysis(payload: GrafanaWebhook, config=settings) -> str | None:
    with tracer.start_as_current_span(
        "enqueue_incident_for_analysis",
        attributes={
            "grafana.receiver": payload.receiver,
            "grafana.status": payload.status,
            "grafana.alert_count": len(payload.alerts),
        },
    ) as span:
        if payload.status != "firing":
            logger.info(
                "Ignoring Grafana webhook with top-level status=%s receiver=%s",
                payload.status,
                payload.receiver,
            )
            span.set_attribute("incident.ignored", True)
            return None

        if not payload.alerts:
            logger.warning(
                "Ignoring Grafana webhook with no alerts receiver=%s status=%s",
                payload.receiver,
                payload.status,
            )
            span.set_attribute("incident.ignored", True)
            return None

        main_alert = payload.alerts[0]
        span.set_attribute("incident.alert_name", main_alert.labels.alertname)
        span.set_attribute("incident.fingerprint", main_alert.fingerprint or "")
        if main_alert.status != "firing":
            logger.info(
                "Ignoring Grafana alert with alert status=%s alertname=%s fingerprint=%s",
                main_alert.status,
                main_alert.labels.alertname,
                main_alert.fingerprint,
            )
            span.set_attribute("incident.ignored", True)
            return None

        existing_incident = find_active_incident_by_fingerprint(
            main_alert.fingerprint,
            main_alert.startsAt,
        )
        if existing_incident:
            span.set_attribute("incident.deduped", True)
            span.set_attribute("incident.id", existing_incident.incident_id)
            logger.info(
                "Deduped alert to existing active incident incident_id=%s alertname=%s fingerprint=%s",
                existing_incident.incident_id,
                main_alert.labels.alertname,
                main_alert.fingerprint,
            )
            return existing_incident.incident_id

        incident_id = create_incident_in_db(payload)
        span.set_attribute("incident.id", incident_id)
        step_id = create_incident_step(
            incident_id,
            kind=IncidentStepKind.ANALYSIS,
            actor_type=IncidentStepActorType.AGENT,
            input_payload=AnalyzeStepInput(
                status=IncidentStatus.ANALYZING.value,
                alert=payload.model_dump(mode="json"),
            ),
        )
        span.set_attribute("step.id", step_id)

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
    langfuse_trace_id = message.langfuse_trace_id
    langfuse_trace_url = message.langfuse_trace_url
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
    with tracer.start_as_current_span(
        "process_agent_result_message_with_details",
        attributes={
            "incident.id": incident_id,
            "step.id": step_id,
            "incident.status": status,
            "step.attempt": attempt,
            "dispatch.id": dispatch_id,
            "agent.result_status": result_status.value,
        },
    ) as span:
        incident = get_incident_detail(incident_id)
        step = get_incident_step(step_id)

        if not incident:
            span.set_attribute("agent.result.outcome", AgentResultProcessingOutcome.INVALID.value)
            span.set_attribute(
                "agent.result.reason", AgentResultProcessingReason.INCIDENT_NOT_FOUND.value
            )
            return AgentResultProcessingResult(
                AgentResultProcessingOutcome.INVALID,
                AgentResultProcessingReason.INCIDENT_NOT_FOUND,
                f"incident_id={incident_id}",
            )
        if not step:
            span.set_attribute("agent.result.outcome", AgentResultProcessingOutcome.INVALID.value)
            span.set_attribute(
                "agent.result.reason", AgentResultProcessingReason.STEP_NOT_FOUND.value
            )
            return AgentResultProcessingResult(
                AgentResultProcessingOutcome.INVALID,
                AgentResultProcessingReason.STEP_NOT_FOUND,
                f"step_id={step_id}",
            )
        if step.incident_id != incident_id:
            span.set_attribute("agent.result.outcome", AgentResultProcessingOutcome.INVALID.value)
            span.set_attribute(
                "agent.result.reason",
                AgentResultProcessingReason.STEP_INCIDENT_MISMATCH.value,
            )
            return AgentResultProcessingResult(
                AgentResultProcessingOutcome.INVALID,
                AgentResultProcessingReason.STEP_INCIDENT_MISMATCH,
                f"step_incident_id={step.incident_id} incident_id={incident_id}",
            )

        if step.attempt is None or step.max_attempts is None:
            span.set_attribute("agent.result.outcome", AgentResultProcessingOutcome.INVALID.value)
            span.set_attribute(
                "agent.result.reason",
                AgentResultProcessingReason.RUNNABLE_STEP_MISSING_ATTEMPT_METADATA.value,
            )
            return AgentResultProcessingResult(
                AgentResultProcessingOutcome.INVALID,
                AgentResultProcessingReason.RUNNABLE_STEP_MISSING_ATTEMPT_METADATA,
                f"step_id={step_id}",
            )

        if step.attempt > attempt:
            span.set_attribute(
                "agent.result.outcome", AgentResultProcessingOutcome.STALE_DUPLICATE.value
            )
            span.set_attribute(
                "agent.result.reason", AgentResultProcessingReason.OLDER_ATTEMPT.value
            )
            return AgentResultProcessingResult(
                AgentResultProcessingOutcome.STALE_DUPLICATE,
                AgentResultProcessingReason.OLDER_ATTEMPT,
                f"message_attempt={attempt} current_attempt={step.attempt}",
            )
        if step.attempt < attempt:
            span.set_attribute("agent.result.outcome", AgentResultProcessingOutcome.INVALID.value)
            span.set_attribute(
                "agent.result.reason", AgentResultProcessingReason.FUTURE_ATTEMPT.value
            )
            return AgentResultProcessingResult(
                AgentResultProcessingOutcome.INVALID,
                AgentResultProcessingReason.FUTURE_ATTEMPT,
                f"message_attempt={attempt} current_attempt={step.attempt}",
            )
        if step.dispatch_id and step.dispatch_id != dispatch_id:
            span.set_attribute(
                "agent.result.outcome", AgentResultProcessingOutcome.STALE_DUPLICATE.value
            )
            span.set_attribute(
                "agent.result.reason",
                AgentResultProcessingReason.DISPATCH_MISMATCH.value,
            )
            return AgentResultProcessingResult(
                AgentResultProcessingOutcome.STALE_DUPLICATE,
                AgentResultProcessingReason.DISPATCH_MISMATCH,
                f"message_dispatch_id={dispatch_id} current_dispatch_id={step.dispatch_id}",
            )

        if step.state in (
            IncidentStepState.COMPLETED,
            IncidentStepState.LEASE_EXPIRED,
            IncidentStepState.FAILED,
            IncidentStepState.CANCELLED,
        ):
            span.set_attribute(
                "agent.result.outcome", AgentResultProcessingOutcome.STALE_DUPLICATE.value
            )
            span.set_attribute(
                "agent.result.reason",
                AgentResultProcessingReason.TERMINAL_STEP_STATE.value,
            )
            return AgentResultProcessingResult(
                AgentResultProcessingOutcome.STALE_DUPLICATE,
                AgentResultProcessingReason.TERMINAL_STEP_STATE,
                f"step_state={step.state.value}",
            )

        if incident.status.value != status:
            if step.state in (IncidentStepState.QUEUED, IncidentStepState.IN_PROGRESS):
                span.set_attribute(
                    "agent.result.outcome", AgentResultProcessingOutcome.INVALID.value
                )
                span.set_attribute(
                    "agent.result.reason",
                    AgentResultProcessingReason.INCIDENT_STATUS_MISMATCH_ACTIVE_STEP.value,
                )
                return AgentResultProcessingResult(
                    AgentResultProcessingOutcome.INVALID,
                    AgentResultProcessingReason.INCIDENT_STATUS_MISMATCH_ACTIVE_STEP,
                    f"incident_status={incident.status.value} message_status={status}",
                )
            span.set_attribute(
                "agent.result.outcome", AgentResultProcessingOutcome.STALE_DUPLICATE.value
            )
            span.set_attribute(
                "agent.result.reason",
                AgentResultProcessingReason.INCIDENT_STATUS_MISMATCH_STALE.value,
            )
            return AgentResultProcessingResult(
                AgentResultProcessingOutcome.STALE_DUPLICATE,
                AgentResultProcessingReason.INCIDENT_STATUS_MISMATCH_STALE,
                f"incident_status={incident.status.value} message_status={status}",
            )

        if step.state not in (IncidentStepState.QUEUED, IncidentStepState.IN_PROGRESS):
            span.set_attribute("agent.result.outcome", AgentResultProcessingOutcome.INVALID.value)
            span.set_attribute(
                "agent.result.reason",
                AgentResultProcessingReason.NON_RUNNABLE_STEP_STATE.value,
            )
            return AgentResultProcessingResult(
                AgentResultProcessingOutcome.INVALID,
                AgentResultProcessingReason.NON_RUNNABLE_STEP_STATE,
                f"step_state={step.state.value}",
            )

        if not mark_step_and_attempt_in_progress(
            step_id,
            incident_id=incident_id,
            attempt=attempt,
            dispatch_id=dispatch_id,
            langfuse_trace_id=langfuse_trace_id,
            langfuse_trace_url=langfuse_trace_url,
        ):
            span.set_attribute(
                "agent.result.outcome", AgentResultProcessingOutcome.STALE_DUPLICATE.value
            )
            span.set_attribute(
                "agent.result.reason",
                AgentResultProcessingReason.IN_PROGRESS_TRANSITION_REJECTED.value,
            )
            return AgentResultProcessingResult(
                AgentResultProcessingOutcome.STALE_DUPLICATE,
                AgentResultProcessingReason.IN_PROGRESS_TRANSITION_REJECTED,
            )

        current_status = IncidentStatus(status)
        if result_status is AgentResultStatus.FAILED:
            result = _handle_failed_agent_result(
                incident_id=incident_id,
                current_status=current_status,
                step_id=step_id,
                step_attempt=step.attempt,
                max_attempts=step.max_attempts,
                attempt=attempt,
                dispatch_id=dispatch_id,
                error_payload=error_payload,
                result_status=result_status,
                langfuse_trace_id=langfuse_trace_id,
                langfuse_trace_url=langfuse_trace_url,
            )
        elif current_status is IncidentStatus.ANALYZING:
            if not isinstance(message, AnalyzeAgentResultMessage):
                raise ValueError("Analyze status requires AnalyzeAgentResultMessage")
            result = _handle_analyzing_result(
                incident_id=incident_id,
                incident=incident,
                step_id=step_id,
                attempt=attempt,
                dispatch_id=dispatch_id,
                result_payload=result_payload,
                result_status=result_status,
                langfuse_trace_id=langfuse_trace_id,
                langfuse_trace_url=langfuse_trace_url,
                message=message,
            )
        elif current_status is IncidentStatus.EXECUTING:
            if not isinstance(message, ExecuteAgentResultMessage):
                raise ValueError("Execute status requires ExecuteAgentResultMessage")
            result = _handle_executing_result(
                incident_id=incident_id,
                incident=incident,
                step_id=step_id,
                attempt=attempt,
                dispatch_id=dispatch_id,
                result_payload=result_payload,
                result_status=result_status,
                langfuse_trace_id=langfuse_trace_id,
                langfuse_trace_url=langfuse_trace_url,
                message=message,
            )
        elif current_status is IncidentStatus.VERIFYING:
            if not isinstance(message, VerifyAgentResultMessage):
                raise ValueError("Verify status requires VerifyAgentResultMessage")
            result = _handle_verifying_result(
                incident_id=incident_id,
                incident=incident,
                step_id=step_id,
                attempt=attempt,
                dispatch_id=dispatch_id,
                result_payload=result_payload,
                result_status=result_status,
                langfuse_trace_id=langfuse_trace_id,
                langfuse_trace_url=langfuse_trace_url,
                message=message,
            )
        else:
            raise ValueError(f"Unsupported incident status for result processing: {status}")

        span.set_attribute("agent.result.outcome", result.outcome.value)
        if result.reason is not None:
            span.set_attribute("agent.result.reason", result.reason.value)
        return result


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

    tracer = trace.get_tracer(__name__)
    context = extract(step.trace_context)

    with tracer.start_as_current_span(
        "queue_existing_step",
        context=context,
        attributes={"incident.id": incident_id, "step.id": step_id},
    ):
        message_id = enqueue_agent_work(
            incident_id,
            step_id,
            status,
            attempt=attempt,
            dispatch_id=dispatch_id,
            input_payload=step.input_payload.model_dump(mode="json", exclude_none=True),
            config=config,
        )
    if message_id is None:
        raise RuntimeError(f"Agent work enqueue did not return a message id for step {step_id}")
    return message_id
