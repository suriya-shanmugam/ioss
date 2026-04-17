import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from boto3.dynamodb.conditions import Attr, ConditionExpressionBuilder
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError
from ioss_common.workflow import IncidentStatus, StepInputPayload
from opentelemetry import trace
from opentelemetry.propagate import inject
from pydantic import BaseModel

from app.config import settings
from app.db.dynamo import get_dynamodb_client
from app.events.builders import build_incident_event
from app.events.models import IncidentEventType
from app.events.publisher import publish_event
from app.models import (
    IncidentStep,
    IncidentStepActorType,
    IncidentStepKind,
    IncidentStepState,
    IncidentWorkflowUpdate,
)
from app.repositories.incident_step_attempts import build_incident_step_attempt_item
from app.repositories.incident_steps import build_incident_step_item
from app.services.incident_lifecycle_state_machine import step_kind_for_runnable_status
from app.tracing_utils import traced

_SERIALIZER = TypeSerializer()
logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__)


@dataclass(frozen=True)
class QueuedStepTransitionResult:
    step_id: str
    dispatch_id: str


@dataclass(frozen=True)
class HistoryStepTransitionResult:
    step_id: str


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _floats_to_decimals(value: Any) -> Any:
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _floats_to_decimals(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_floats_to_decimals(v) for v in value]
    return value


def _serialize_value(value: Any) -> dict[str, Any]:
    return _SERIALIZER.serialize(_floats_to_decimals(value))


def _serialize_item(item: dict[str, Any]) -> dict[str, Any]:
    return {key: _serialize_value(value) for key, value in item.items()}


def _serialize_payload(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", exclude_none=True)
    return value


def _trace_update_fields(
    langfuse_trace_id: str | None,
    langfuse_trace_url: str | None,
) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    if langfuse_trace_id is not None:
        fields["langfuse_trace_id"] = langfuse_trace_id
    if langfuse_trace_url is not None:
        fields["langfuse_trace_url"] = langfuse_trace_url
    return fields


def _build_history_step_item(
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


def _build_queued_step_artifacts(
    incident_id: str,
    *,
    status: IncidentStatus,
    input_payload: StepInputPayload | dict[str, Any],
    config=settings,
    step_id: str | None = None,
    actor_type: IncidentStepActorType = IncidentStepActorType.AGENT,
) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
    created_at = _now_iso()
    dispatch_id = f"dispatch-{uuid.uuid4().hex[:12]}"
    next_step_id = step_id or f"step-{str(uuid.uuid4())[:8]}"
    serialized_input_payload = _serialize_payload(input_payload)
    lease_until = (
        (datetime.now(timezone.utc) + timedelta(seconds=config.AGENT_STEP_LEASE_SECONDS))
        .isoformat()
        .replace("+00:00", "Z")
    )
    step_item = build_incident_step_item(
        incident_id,
        step_id=next_step_id,
        kind=step_kind_for_runnable_status(status),
        actor_type=actor_type,
        state=IncidentStepState.QUEUED,
        attempt=1,
        max_attempts=config.AGENT_STEP_MAX_ATTEMPTS,
        input_payload=serialized_input_payload,
        claimed_until=lease_until,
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
        claimed_until=lease_until,
        created_at=created_at,
        updated_at=created_at,
    )
    return next_step_id, dispatch_id, step_item, attempt_item


def _build_condition_expression(condition_expression) -> tuple[str, dict[str, str], dict[str, Any]]:
    builder = ConditionExpressionBuilder()
    built = builder.build_expression(condition_expression)
    return (
        built.condition_expression,
        built.attribute_name_placeholders,
        built.attribute_value_placeholders,
    )


def _build_update_transaction(
    *,
    table_name: str,
    key: dict[str, Any],
    set_values: dict[str, Any] | None = None,
    remove_fields: list[str] | None = None,
    condition_expression=None,
) -> dict[str, Any]:
    set_values = set_values or {}
    remove_fields = remove_fields or []

    expression_names: dict[str, str] = {}
    expression_values: dict[str, Any] = {}
    set_clauses: list[str] = []
    remove_clauses: list[str] = []

    for index, (field, value) in enumerate(set_values.items()):
        name_placeholder = f"#set{index}"
        value_placeholder = f":set{index}"
        expression_names[name_placeholder] = field
        expression_values[value_placeholder] = value
        set_clauses.append(f"{name_placeholder} = {value_placeholder}")

    offset = len(set_clauses)
    for index, field in enumerate(remove_fields):
        name_placeholder = f"#rm{index + offset}"
        expression_names[name_placeholder] = field
        remove_clauses.append(name_placeholder)

    update_expression_parts: list[str] = []
    if set_clauses:
        update_expression_parts.append("SET " + ", ".join(set_clauses))
    if remove_clauses:
        update_expression_parts.append("REMOVE " + ", ".join(remove_clauses))

    update: dict[str, Any] = {
        "TableName": table_name,
        "Key": _serialize_item(key),
        "UpdateExpression": " ".join(update_expression_parts),
    }

    if condition_expression is not None:
        condition, condition_names, condition_values = _build_condition_expression(
            condition_expression
        )
        update["ConditionExpression"] = condition
        expression_names.update(condition_names)
        expression_values.update(condition_values)

    if expression_names:
        update["ExpressionAttributeNames"] = expression_names
    if expression_values:
        update["ExpressionAttributeValues"] = _serialize_item(expression_values)

    return {"Update": update}


def _build_put_transaction(
    *,
    table_name: str,
    item: dict[str, Any],
    condition_expression=None,
) -> dict[str, Any]:
    put: dict[str, Any] = {
        "TableName": table_name,
        "Item": _serialize_item(item),
    }
    if condition_expression is not None:
        condition, condition_names, condition_values = _build_condition_expression(
            condition_expression
        )
        put["ConditionExpression"] = condition
        if condition_names:
            put["ExpressionAttributeNames"] = condition_names
        if condition_values:
            put["ExpressionAttributeValues"] = _serialize_item(condition_values)
    return {"Put": put}


def _is_conditional_transaction_failure(exc: ClientError) -> bool:
    if exc.response.get("Error", {}).get("Code") != "TransactionCanceledException":
        return False
    reasons = exc.response.get("CancellationReasons") or []
    return bool(reasons) and all(
        reason.get("Code") in {"None", "ConditionalCheckFailed"} for reason in reasons
    )


def _format_transaction_debug_payload(transact_items: list[dict[str, Any]]) -> str:
    return json.dumps(transact_items, indent=2, sort_keys=True, default=str)


def _format_client_error_response(exc: ClientError) -> str:
    return json.dumps(exc.response, indent=2, sort_keys=True, default=str)


def _log_transaction_failure(exc: ClientError, transact_items: list[dict[str, Any]]) -> None:
    error = exc.response.get("Error", {})
    cancellation_reasons = exc.response.get("CancellationReasons") or []
    logger.exception(
        "DynamoDB transaction failed code=%s message=%s cancellation_reasons=%s",
        error.get("Code"),
        error.get("Message"),
        cancellation_reasons,
    )
    logger.error("DynamoDB transaction failure response:\n%s", _format_client_error_response(exc))
    logger.error(
        "DynamoDB transaction failure transact_items:\n%s",
        _format_transaction_debug_payload(transact_items),
    )


def _transact_write_items(transact_items: list[dict[str, Any]]) -> bool:
    try:
        get_dynamodb_client().transact_write_items(TransactItems=transact_items)
        return True
    except ClientError as exc:
        if _is_conditional_transaction_failure(exc):
            logger.info(
                "DynamoDB transaction cancelled due to conditional check failure "
                "cancellation_reasons=%s transact_items=%s",
                exc.response.get("CancellationReasons") or [],
                _format_transaction_debug_payload(transact_items),
            )
            return False
        _log_transaction_failure(exc, transact_items)
        raise


def _publish_incident_updated_event(incident_id: str) -> None:
    try:
        publish_event(build_incident_event(IncidentEventType.INCIDENT_UPDATED, incident_id))
    except Exception:
        logger.exception(
            "Failed to publish workflow incident updated event incident_id=%s",
            incident_id,
        )


def _build_incident_update_transaction(
    *,
    incident_id: str,
    set_values: dict[str, Any],
    condition_expression=None,
) -> dict[str, Any]:
    serialized_values = {
        key: _serialize_payload(value) if isinstance(value, BaseModel) else value
        for key, value in set_values.items()
    }
    return _build_update_transaction(
        table_name=settings.DYNAMODB_TABLE_NAME,
        key={"incident_id": incident_id},
        set_values=serialized_values,
        condition_expression=condition_expression,
    )


def _build_incident_step_put_transaction(
    item: dict[str, Any], *, condition_expression=None
) -> dict[str, Any]:
    return _build_put_transaction(
        table_name=settings.INCIDENT_STEPS_TABLE_NAME,
        item=item,
        condition_expression=condition_expression,
    )


def _build_incident_step_attempt_put_transaction(
    item: dict[str, Any],
    *,
    condition_expression=None,
) -> dict[str, Any]:
    return _build_put_transaction(
        table_name=settings.INCIDENT_STEP_ATTEMPTS_TABLE_NAME,
        item=item,
        condition_expression=condition_expression,
    )


def _build_mark_step_and_attempt_dispatched_transact_items(
    step: IncidentStep,
    *,
    incident_id: str,
    workflow_status: str,
    attempt: int,
    dispatch_id: str,
    claimed_until: str,
    expected_states: tuple[IncidentStepState, ...],
) -> list[dict[str, Any]]:
    if step.input_payload is None:
        raise ValueError(f"Step {step.step_id} is not runnable and cannot be dispatched")

    now = _now_iso()
    state_checks = " OR ".join(
        f"#state = :expected_state_{index}" for index, _ in enumerate(expected_states)
    )
    condition_expression = f"#attempt = :attempt AND ({state_checks})"

    update_expression = "SET #updated_at = :updated_at, #state = :queued, #dispatch_id = :dispatch_id, #claimed_until = :claimed_until"
    expression_attribute_names = {
        "#attempt": "attempt",
        "#updated_at": "updated_at",
        "#state": "state",
        "#dispatch_id": "dispatch_id",
        "#claimed_until": "claimed_until",
    }
    expression_attribute_values: dict[str, Any] = {
        ":attempt": attempt,
        ":updated_at": now,
        ":queued": IncidentStepState.QUEUED.value,
        ":dispatch_id": dispatch_id,
        ":claimed_until": claimed_until,
    }
    trace_context: dict[str, str] = {}
    inject(trace_context)
    if step.next_run_at is not None:
        update_expression += " REMOVE #next_run_at"
        expression_attribute_names["#next_run_at"] = "next_run_at"

    for index, expected_state in enumerate(expected_states):
        expression_attribute_values[f":expected_state_{index}"] = expected_state.value

    return [
        {
            "Update": {
                "TableName": settings.INCIDENT_STEPS_TABLE_NAME,
                "Key": _serialize_item({"step_id": step.step_id}),
                "UpdateExpression": update_expression,
                "ConditionExpression": condition_expression,
                "ExpressionAttributeNames": expression_attribute_names,
                "ExpressionAttributeValues": _serialize_item(expression_attribute_values),
            }
        },
        {
            "Put": {
                "TableName": settings.INCIDENT_STEP_ATTEMPTS_TABLE_NAME,
                "Item": _serialize_item(
                    {
                        "step_id": step.step_id,
                        "attempt": attempt,
                        "incident_id": incident_id,
                        "dispatch_id": dispatch_id,
                        "workflow_status": workflow_status,
                        "step_state": IncidentStepState.QUEUED.value,
                        "trace_context": trace_context,
                        "result_status": None,
                        "input_payload": step.input_payload.model_dump(
                            mode="json", exclude_none=True
                        ),
                        "result_payload": None,
                        "error_payload": None,
                        "worker_id": None,
                        "claimed_until": claimed_until,
                        "started_at": None,
                        "finished_at": None,
                        "created_at": now,
                        "updated_at": now,
                    }
                ),
                "ConditionExpression": "attribute_not_exists(#step_id) AND attribute_not_exists(#attempt)",
                "ExpressionAttributeNames": {
                    "#step_id": "step_id",
                    "#attempt": "attempt",
                },
            }
        },
    ]


@traced(
    "mark_step_and_attempt_dispatched",
    attrs={
        "incident_id": "incident.id",
        "step": ("step.id", lambda step: step.step_id),
        "workflow_status": "incident.status",
        "attempt": "step.attempt",
        "dispatch_id": "dispatch.id",
    },
)
def mark_step_and_attempt_dispatched(
    step: IncidentStep,
    *,
    incident_id: str,
    workflow_status: str,
    attempt: int,
    dispatch_id: str,
    claimed_until: str,
    expected_states: tuple[IncidentStepState, ...],
) -> bool:
    transact_items = _build_mark_step_and_attempt_dispatched_transact_items(
        step,
        incident_id=incident_id,
        workflow_status=workflow_status,
        attempt=attempt,
        dispatch_id=dispatch_id,
        claimed_until=claimed_until,
        expected_states=expected_states,
    )
    updated = _transact_write_items(transact_items)
    if updated:
        _publish_incident_updated_event(incident_id)
    return updated


def _build_mark_step_and_attempt_completed_transact_items(
    step_id: str,
    *,
    attempt: int,
    dispatch_id: str,
    result_payload: Any | None,
    result_status: str,
    langfuse_trace_id: str | None = None,
    langfuse_trace_url: str | None = None,
) -> list[dict[str, Any]]:
    now = _now_iso()
    condition = (
        Attr("attempt").eq(attempt)
        & Attr("dispatch_id").eq(dispatch_id)
        & Attr("state").eq(IncidentStepState.IN_PROGRESS.value)
    )
    return [
        _build_update_transaction(
            table_name=settings.INCIDENT_STEPS_TABLE_NAME,
            key={"step_id": step_id},
            set_values={
                "updated_at": now,
                "state": IncidentStepState.COMPLETED.value,
                "result_payload": result_payload,
            },
            remove_fields=["claimed_until", "error_payload"],
            condition_expression=condition,
        ),
        _build_update_transaction(
            table_name=settings.INCIDENT_STEP_ATTEMPTS_TABLE_NAME,
            key={"step_id": step_id, "attempt": attempt},
            set_values={
                "updated_at": now,
                "step_state": IncidentStepState.COMPLETED.value,
                "result_status": result_status,
                "result_payload": result_payload,
                "finished_at": now,
                **_trace_update_fields(langfuse_trace_id, langfuse_trace_url),
            },
            remove_fields=["claimed_until"],
            condition_expression=Attr("dispatch_id").eq(dispatch_id),
        ),
    ]


@traced(
    "mark_step_and_attempt_in_progress",
    attrs={
        "step_id": "step.id",
        "attempt": "step.attempt",
        "dispatch_id": "dispatch.id",
    },
)
def mark_step_and_attempt_in_progress(
    step_id: str,
    *,
    incident_id: str,
    attempt: int,
    dispatch_id: str,
    langfuse_trace_id: str | None = None,
    langfuse_trace_url: str | None = None,
) -> bool:
    now = _now_iso()
    condition = (
        Attr("attempt").eq(attempt)
        & Attr("dispatch_id").eq(dispatch_id)
        & (
            Attr("state").eq(IncidentStepState.QUEUED.value)
            | Attr("state").eq(IncidentStepState.IN_PROGRESS.value)
        )
    )
    transact_items = [
        _build_update_transaction(
            table_name=settings.INCIDENT_STEPS_TABLE_NAME,
            key={"step_id": step_id},
            set_values={
                "updated_at": now,
                "state": IncidentStepState.IN_PROGRESS.value,
            },
            condition_expression=condition,
        ),
        _build_update_transaction(
            table_name=settings.INCIDENT_STEP_ATTEMPTS_TABLE_NAME,
            key={"step_id": step_id, "attempt": attempt},
            set_values={
                "updated_at": now,
                "step_state": IncidentStepState.IN_PROGRESS.value,
                "started_at": now,
                **_trace_update_fields(langfuse_trace_id, langfuse_trace_url),
            },
            condition_expression=Attr("dispatch_id").eq(dispatch_id),
        ),
    ]
    updated = _transact_write_items(transact_items)
    if updated:
        _publish_incident_updated_event(incident_id)
    return updated


def _build_mark_step_and_attempt_retry_scheduled_transact_items(
    step_id: str,
    *,
    attempt: int,
    dispatch_id: str,
    next_attempt: int,
    next_run_at: str,
    error_payload: Any | None,
    result_status: str,
    langfuse_trace_id: str | None = None,
    langfuse_trace_url: str | None = None,
) -> list[dict[str, Any]]:
    now = _now_iso()
    condition = (
        Attr("attempt").eq(attempt)
        & Attr("dispatch_id").eq(dispatch_id)
        & Attr("state").eq(IncidentStepState.IN_PROGRESS.value)
    )
    transact_items = [
        _build_update_transaction(
            table_name=settings.INCIDENT_STEPS_TABLE_NAME,
            key={"step_id": step_id},
            set_values={
                "updated_at": now,
                "state": IncidentStepState.RETRY_SCHEDULED.value,
                "attempt": next_attempt,
                "next_run_at": next_run_at,
                "error_payload": error_payload,
                "dispatch_id": dispatch_id,
            },
            remove_fields=["claimed_until"],
            condition_expression=condition,
        ),
        _build_update_transaction(
            table_name=settings.INCIDENT_STEP_ATTEMPTS_TABLE_NAME,
            key={"step_id": step_id, "attempt": attempt},
            set_values={
                "updated_at": now,
                "step_state": IncidentStepState.RETRY_SCHEDULED.value,
                "result_status": result_status,
                "error_payload": error_payload,
                "finished_at": now,
                **_trace_update_fields(langfuse_trace_id, langfuse_trace_url),
            },
            remove_fields=["claimed_until"],
            condition_expression=Attr("dispatch_id").eq(dispatch_id),
        ),
    ]
    return transact_items


def _build_mark_step_and_attempt_failed_transact_items(
    step_id: str,
    *,
    attempt: int,
    dispatch_id: str,
    error_payload: Any | None,
    result_status: str,
    langfuse_trace_id: str | None = None,
    langfuse_trace_url: str | None = None,
) -> list[dict[str, Any]]:
    now = _now_iso()
    condition = (
        Attr("attempt").eq(attempt)
        & Attr("dispatch_id").eq(dispatch_id)
        & Attr("state").eq(IncidentStepState.IN_PROGRESS.value)
    )
    transact_items = [
        _build_update_transaction(
            table_name=settings.INCIDENT_STEPS_TABLE_NAME,
            key={"step_id": step_id},
            set_values={
                "updated_at": now,
                "state": IncidentStepState.FAILED.value,
                "error_payload": error_payload,
            },
            remove_fields=["claimed_until"],
            condition_expression=condition,
        ),
        _build_update_transaction(
            table_name=settings.INCIDENT_STEP_ATTEMPTS_TABLE_NAME,
            key={"step_id": step_id, "attempt": attempt},
            set_values={
                "updated_at": now,
                "step_state": IncidentStepState.FAILED.value,
                "result_status": result_status,
                "error_payload": error_payload,
                "finished_at": now,
                **_trace_update_fields(langfuse_trace_id, langfuse_trace_url),
            },
            remove_fields=["claimed_until"],
            condition_expression=Attr("dispatch_id").eq(dispatch_id),
        ),
    ]
    return transact_items


@traced(
    "complete_step_and_update_incident",
    attrs={
        "incident_id": "incident.id",
        "current_status": ("incident.current_status", lambda status: status.value),
        "step_id": "step.id",
        "attempt": "step.attempt",
        "dispatch_id": "dispatch.id",
    },
)
def complete_step_and_update_incident(
    *,
    incident_id: str,
    current_status,
    step_id: str,
    attempt: int,
    dispatch_id: str,
    result_payload: Any | None,
    result_status: str,
    langfuse_trace_id: str | None = None,
    langfuse_trace_url: str | None = None,
    incident_updates: IncidentWorkflowUpdate,
) -> bool:
    transact_items = _build_mark_step_and_attempt_completed_transact_items(
        step_id,
        attempt=attempt,
        dispatch_id=dispatch_id,
        result_payload=result_payload,
        result_status=result_status,
        langfuse_trace_id=langfuse_trace_id,
        langfuse_trace_url=langfuse_trace_url,
    )
    transact_items.append(
        _build_incident_update_transaction(
            incident_id=incident_id,
            set_values=incident_updates.model_dump(mode="json", exclude_none=True),
            condition_expression=Attr("status").eq(current_status.value),
        )
    )
    updated = _transact_write_items(transact_items)
    if updated:
        _publish_incident_updated_event(incident_id)
    return updated


def complete_step_and_create_history_step(
    *,
    incident_id: str,
    current_status,
    step_id: str,
    attempt: int,
    dispatch_id: str,
    result_payload: Any | None,
    result_status: str,
    langfuse_trace_id: str | None = None,
    langfuse_trace_url: str | None = None,
    history_step_kind: IncidentStepKind,
    history_actor_type: IncidentStepActorType,
    history_payload: dict[str, Any],
    history_step_id: str | None = None,
    incident_updates: IncidentWorkflowUpdate,
) -> HistoryStepTransitionResult | None:
    history_step_item = _build_history_step_item(
        incident_id,
        kind=history_step_kind,
        actor_type=history_actor_type,
        payload=history_payload,
        step_id=history_step_id,
    )
    transact_items = _build_mark_step_and_attempt_completed_transact_items(
        step_id,
        attempt=attempt,
        dispatch_id=dispatch_id,
        result_payload=result_payload,
        result_status=result_status,
        langfuse_trace_id=langfuse_trace_id,
        langfuse_trace_url=langfuse_trace_url,
    )
    transact_items.append(
        _build_incident_step_put_transaction(
            history_step_item,
            condition_expression=Attr("step_id").not_exists(),
        )
    )
    transact_items.append(
        _build_incident_update_transaction(
            incident_id=incident_id,
            set_values=incident_updates.model_dump(mode="json", exclude_none=True),
            condition_expression=Attr("status").eq(current_status.value),
        )
    )
    if not _transact_write_items(transact_items):
        return None
    _publish_incident_updated_event(incident_id)
    return HistoryStepTransitionResult(step_id=history_step_item["step_id"])


@traced(
    "complete_step_and_queue_followup",
    attrs={
        "incident_id": "incident.id",
        "current_status": ("incident.current_status", lambda status: status.value),
        "next_status": ("incident.next_status", lambda status: status.value),
        "step_id": "step.id",
        "attempt": "step.attempt",
        "dispatch_id": "dispatch.id",
    },
    result_attrs=lambda result: (
        {"next_step.id": result.step_id, "next_dispatch.id": result.dispatch_id}
        if result is not None
        else {}
    ),
)
def complete_step_and_queue_followup(
    *,
    incident_id: str,
    current_status,
    step_id: str,
    attempt: int,
    dispatch_id: str,
    result_payload: Any | None,
    result_status: str,
    langfuse_trace_id: str | None = None,
    langfuse_trace_url: str | None = None,
    next_status: IncidentStatus,
    next_input_payload: StepInputPayload | dict[str, Any],
    incident_updates: IncidentWorkflowUpdate,
    config=settings,
    next_step_id: str | None = None,
    next_actor_type: IncidentStepActorType = IncidentStepActorType.AGENT,
) -> QueuedStepTransitionResult | None:
    next_step_id, next_dispatch_id, next_step_item, next_attempt_item = (
        _build_queued_step_artifacts(
            incident_id,
            status=next_status,
            input_payload=next_input_payload,
            config=config,
            step_id=next_step_id,
            actor_type=next_actor_type,
        )
    )
    transact_items = _build_mark_step_and_attempt_completed_transact_items(
        step_id,
        attempt=attempt,
        dispatch_id=dispatch_id,
        result_payload=result_payload,
        result_status=result_status,
        langfuse_trace_id=langfuse_trace_id,
        langfuse_trace_url=langfuse_trace_url,
    )
    transact_items.extend(
        [
            _build_incident_step_put_transaction(
                next_step_item,
                condition_expression=Attr("step_id").not_exists(),
            ),
            _build_incident_step_attempt_put_transaction(
                next_attempt_item,
                condition_expression=Attr("step_id").not_exists() & Attr("attempt").not_exists(),
            ),
            _build_incident_update_transaction(
                incident_id=incident_id,
                set_values=incident_updates.model_dump(mode="json", exclude_none=True),
                condition_expression=Attr("status").eq(current_status.value),
            ),
        ]
    )
    if not _transact_write_items(transact_items):
        return None
    _publish_incident_updated_event(incident_id)
    return QueuedStepTransitionResult(step_id=next_step_id, dispatch_id=next_dispatch_id)


@traced(
    "schedule_step_retry_and_record_incident",
    attrs={
        "incident_id": "incident.id",
        "current_status": ("incident.current_status", lambda status: status.value),
        "step_id": "step.id",
        "attempt": "step.attempt",
        "next_attempt": "step.next_attempt",
        "dispatch_id": "dispatch.id",
    },
)
def schedule_step_retry_and_record_incident(
    *,
    incident_id: str,
    current_status,
    step_id: str,
    attempt: int,
    dispatch_id: str,
    next_attempt: int,
    next_run_at: str,
    error_payload: Any | None,
    result_status: str,
    langfuse_trace_id: str | None = None,
    langfuse_trace_url: str | None = None,
    incident_updates: IncidentWorkflowUpdate,
) -> bool:
    updated = _transact_write_items(
        _build_mark_step_and_attempt_retry_scheduled_transact_items(
            step_id,
            attempt=attempt,
            dispatch_id=dispatch_id,
            next_attempt=next_attempt,
            next_run_at=next_run_at,
            error_payload=error_payload,
            result_status=result_status,
            langfuse_trace_id=langfuse_trace_id,
            langfuse_trace_url=langfuse_trace_url,
        )
        + [
            _build_incident_update_transaction(
                incident_id=incident_id,
                set_values=incident_updates.model_dump(mode="json", exclude_none=True),
                condition_expression=Attr("status").eq(current_status.value),
            )
        ]
    )
    if updated:
        _publish_incident_updated_event(incident_id)
    return updated


@traced(
    "fail_step_and_transition_incident",
    attrs={
        "incident_id": "incident.id",
        "current_status": ("incident.current_status", lambda status: status.value),
        "step_id": "step.id",
        "attempt": "step.attempt",
        "dispatch_id": "dispatch.id",
    },
)
def fail_step_and_transition_incident(
    *,
    incident_id: str,
    current_status,
    step_id: str,
    attempt: int,
    dispatch_id: str,
    error_payload: Any | None,
    result_status: str,
    langfuse_trace_id: str | None = None,
    langfuse_trace_url: str | None = None,
    incident_updates: IncidentWorkflowUpdate,
) -> bool:
    updated = _transact_write_items(
        _build_mark_step_and_attempt_failed_transact_items(
            step_id,
            attempt=attempt,
            dispatch_id=dispatch_id,
            error_payload=error_payload,
            result_status=result_status,
            langfuse_trace_id=langfuse_trace_id,
            langfuse_trace_url=langfuse_trace_url,
        )
        + [
            _build_incident_update_transaction(
                incident_id=incident_id,
                set_values=incident_updates.model_dump(mode="json", exclude_none=True),
                condition_expression=Attr("status").eq(current_status.value),
            )
        ]
    )
    if updated:
        _publish_incident_updated_event(incident_id)
    return updated


def approve_remediation_and_start_execution(
    *,
    incident_id: str,
    plan_step_id: str,
    actor: str,
    acted_at: str,
    execution_input_payload: StepInputPayload | dict[str, Any],
    incident_updates: IncidentWorkflowUpdate,
    config=settings,
    approval_step_id: str | None = None,
    execution_step_id: str | None = None,
) -> QueuedStepTransitionResult | None:
    approval_step_item = _build_history_step_item(
        incident_id,
        kind=IncidentStepKind.APPROVAL,
        actor_type=IncidentStepActorType.HUMAN,
        payload={
            "decision": "approved",
            "plan_step_id": plan_step_id,
            "actor": actor,
            "acted_at": acted_at,
        },
        step_id=approval_step_id,
    )
    (
        execution_step_id,
        execution_dispatch_id,
        execution_step_item,
        execution_attempt_item,
    ) = _build_queued_step_artifacts(
        incident_id,
        status=IncidentStatus.EXECUTING,
        input_payload=execution_input_payload,
        config=config,
        step_id=execution_step_id,
    )
    approval_condition = (
        Attr("status").eq("pending_approval")
        & Attr("remediation.plan_step_id").eq(plan_step_id)
        & Attr("remediation.status").eq("proposed")
    )
    if not _transact_write_items(
        [
            _build_incident_step_put_transaction(
                approval_step_item,
                condition_expression=Attr("step_id").not_exists(),
            ),
            _build_incident_step_put_transaction(
                execution_step_item,
                condition_expression=Attr("step_id").not_exists(),
            ),
            _build_incident_step_attempt_put_transaction(
                execution_attempt_item,
                condition_expression=Attr("step_id").not_exists() & Attr("attempt").not_exists(),
            ),
            _build_incident_update_transaction(
                incident_id=incident_id,
                set_values=incident_updates.model_dump(mode="json", exclude_none=True),
                condition_expression=approval_condition,
            ),
        ]
    ):
        return None
    _publish_incident_updated_event(incident_id)
    return QueuedStepTransitionResult(step_id=execution_step_id, dispatch_id=execution_dispatch_id)


def reject_remediation_and_escalate(
    *,
    incident_id: str,
    plan_step_id: str,
    actor: str,
    acted_at: str,
    reason: str,
    incident_updates: IncidentWorkflowUpdate,
    approval_step_id: str | None = None,
    escalation_step_id: str | None = None,
) -> bool:
    approval_step_item = _build_history_step_item(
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
        step_id=approval_step_id,
    )
    escalation_step_item = _build_history_step_item(
        incident_id,
        kind=IncidentStepKind.ESCALATION,
        actor_type=IncidentStepActorType.SYSTEM,
        payload={
            "reason": "remediation_rejected",
            "plan_step_id": plan_step_id,
            "rejection_reason": reason,
        },
        step_id=escalation_step_id,
    )
    rejection_condition = (
        Attr("status").eq("pending_approval")
        & Attr("remediation.plan_step_id").eq(plan_step_id)
        & Attr("remediation.status").eq("proposed")
    )
    updated = _transact_write_items(
        [
            _build_incident_step_put_transaction(
                approval_step_item,
                condition_expression=Attr("step_id").not_exists(),
            ),
            _build_incident_step_put_transaction(
                escalation_step_item,
                condition_expression=Attr("step_id").not_exists(),
            ),
            _build_incident_update_transaction(
                incident_id=incident_id,
                set_values=incident_updates.model_dump(mode="json", exclude_none=True),
                condition_expression=rejection_condition,
            ),
        ]
    )
    if updated:
        _publish_incident_updated_event(incident_id)
    return updated
