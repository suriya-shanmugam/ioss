import json
import logging
from datetime import datetime, timezone
from typing import Any

from boto3.dynamodb.conditions import Attr, ConditionExpressionBuilder
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

from app.config import settings
from app.db.dynamo import get_dynamodb_client
from app.models.schemas import IncidentStep, IncidentStepState

_SERIALIZER = TypeSerializer()
logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _serialize_value(value: Any) -> dict[str, Any]:
    return _SERIALIZER.serialize(value)


def _serialize_item(item: dict[str, Any]) -> dict[str, Any]:
    return {key: _serialize_value(value) for key, value in item.items()}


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


def transact_write_items(transact_items: list[dict[str, Any]]) -> bool:
    return _transact_write_items(transact_items)


def build_incident_update_transaction(
    *,
    incident_id: str,
    set_values: dict[str, Any],
    condition_expression=None,
) -> dict[str, Any]:
    return _build_update_transaction(
        table_name=settings.DYNAMODB_TABLE_NAME,
        key={"incident_id": incident_id},
        set_values=set_values,
        condition_expression=condition_expression,
    )


def build_incident_step_put_transaction(
    item: dict[str, Any], *, condition_expression=None
) -> dict[str, Any]:
    return _build_put_transaction(
        table_name=settings.INCIDENT_STEPS_TABLE_NAME,
        item=item,
        condition_expression=condition_expression,
    )


def build_incident_step_attempt_put_transaction(
    item: dict[str, Any],
    *,
    condition_expression=None,
) -> dict[str, Any]:
    return _build_put_transaction(
        table_name=settings.INCIDENT_STEP_ATTEMPTS_TABLE_NAME,
        item=item,
        condition_expression=condition_expression,
    )


def build_mark_step_and_attempt_dispatched_transact_items(
    step: IncidentStep,
    *,
    incident_id: str,
    workflow_status: str,
    attempt: int,
    dispatch_id: str,
    claimed_until: str,
    worker_message_id: str | None,
    expected_states: tuple[IncidentStepState, ...],
) -> bool:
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
    if worker_message_id is not None:
        update_expression += ", #worker_message_id = :worker_message_id"
        expression_attribute_names["#worker_message_id"] = "worker_message_id"
        expression_attribute_values[":worker_message_id"] = worker_message_id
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
                        "result_status": None,
                        "input_payload": step.input_payload.model_dump(
                            mode="json", exclude_none=True
                        ),
                        "result_payload": None,
                        "error_payload": None,
                        "worker_id": None,
                        "worker_message_id": worker_message_id,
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


def mark_step_and_attempt_dispatched(
    step: IncidentStep,
    *,
    incident_id: str,
    workflow_status: str,
    attempt: int,
    dispatch_id: str,
    claimed_until: str,
    worker_message_id: str | None,
    expected_states: tuple[IncidentStepState, ...],
) -> bool:
    transact_items = build_mark_step_and_attempt_dispatched_transact_items(
        step,
        incident_id=incident_id,
        workflow_status=workflow_status,
        attempt=attempt,
        dispatch_id=dispatch_id,
        claimed_until=claimed_until,
        worker_message_id=worker_message_id,
        expected_states=expected_states,
    )
    return _transact_write_items(transact_items)


def build_mark_step_and_attempt_completed_transact_items(
    step_id: str,
    *,
    attempt: int,
    dispatch_id: str,
    result_payload: Any | None,
    result_status: str,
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
            },
            remove_fields=["claimed_until"],
            condition_expression=Attr("dispatch_id").eq(dispatch_id),
        ),
    ]


def mark_step_and_attempt_in_progress(step_id: str, *, attempt: int, dispatch_id: str) -> bool:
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
            },
            condition_expression=Attr("dispatch_id").eq(dispatch_id),
        ),
    ]
    return _transact_write_items(transact_items)


def mark_step_and_attempt_retry_scheduled(
    step_id: str,
    *,
    attempt: int,
    dispatch_id: str,
    next_attempt: int,
    next_run_at: str,
    error_payload: Any | None,
    result_status: str,
) -> bool:
    transact_items = build_mark_step_and_attempt_retry_scheduled_transact_items(
        step_id,
        attempt=attempt,
        dispatch_id=dispatch_id,
        next_attempt=next_attempt,
        next_run_at=next_run_at,
        error_payload=error_payload,
        result_status=result_status,
    )
    return _transact_write_items(transact_items)


def build_mark_step_and_attempt_retry_scheduled_transact_items(
    step_id: str,
    *,
    attempt: int,
    dispatch_id: str,
    next_attempt: int,
    next_run_at: str,
    error_payload: Any | None,
    result_status: str,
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
            },
            remove_fields=["claimed_until"],
            condition_expression=Attr("dispatch_id").eq(dispatch_id),
        ),
    ]
    return transact_items


def mark_step_and_attempt_failed(
    step_id: str,
    *,
    attempt: int,
    dispatch_id: str,
    error_payload: Any | None,
    result_status: str,
) -> bool:
    transact_items = build_mark_step_and_attempt_failed_transact_items(
        step_id,
        attempt=attempt,
        dispatch_id=dispatch_id,
        error_payload=error_payload,
        result_status=result_status,
    )
    return _transact_write_items(transact_items)


def build_mark_step_and_attempt_failed_transact_items(
    step_id: str,
    *,
    attempt: int,
    dispatch_id: str,
    error_payload: Any | None,
    result_status: str,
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
            },
            remove_fields=["claimed_until"],
            condition_expression=Attr("dispatch_id").eq(dispatch_id),
        ),
    ]
    return transact_items


def mark_step_and_attempt_completed(
    step_id: str,
    *,
    attempt: int,
    dispatch_id: str,
    result_payload: Any | None,
    result_status: str,
) -> bool:
    transact_items = build_mark_step_and_attempt_completed_transact_items(
        step_id,
        attempt=attempt,
        dispatch_id=dispatch_id,
        result_payload=result_payload,
        result_status=result_status,
    )
    return _transact_write_items(transact_items)
