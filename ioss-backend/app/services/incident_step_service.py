import uuid
from datetime import datetime, timezone
from typing import Any

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError
from pydantic import BaseModel

from app.db.dynamo import get_incident_steps_table
from app.models.schemas import (
    RUNNABLE_INCIDENT_STEP_KINDS,
    IncidentStep,
    IncidentStepActorType,
    IncidentStepKind,
    IncidentStepState,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _serialize_payload(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", exclude_none=True)
    return value


def build_incident_step_item(
    incident_id: str,
    *,
    step_id: str,
    kind: IncidentStepKind = IncidentStepKind.ANALYSIS,
    actor_type: IncidentStepActorType = IncidentStepActorType.AGENT,
    state: IncidentStepState = IncidentStepState.PENDING,
    input_payload: Any | None = None,
    payload: dict[str, Any] | None = None,
    max_attempts: int = 3,
    attempt: int | None = None,
    next_run_at: str | None = None,
    result_payload: Any | None = None,
    error_payload: Any | None = None,
    claimed_until: str | None = None,
    dispatch_id: str | None = None,
    worker_message_id: str | None = None,
    created_at: str | None = None,
    updated_at: str | None = None,
) -> dict[str, Any]:
    created_timestamp = created_at or _now_iso()
    updated_timestamp = updated_at or created_timestamp
    return {
        "step_id": step_id,
        "incident_id": incident_id,
        "kind": kind.value if isinstance(kind, IncidentStepKind) else kind,
        "actor_type": actor_type.value
        if isinstance(actor_type, IncidentStepActorType)
        else actor_type,
        "state": state.value if isinstance(state, IncidentStepState) else state,
        "attempt": attempt
        if attempt is not None
        else 1
        if kind in RUNNABLE_INCIDENT_STEP_KINDS
        else None,
        "max_attempts": max_attempts if kind in RUNNABLE_INCIDENT_STEP_KINDS else None,
        "next_run_at": next_run_at,
        "input_payload": _serialize_payload(input_payload) if input_payload is not None else None,
        "payload": payload,
        "result_payload": _serialize_payload(result_payload)
        if result_payload is not None
        else None,
        "error_payload": _serialize_payload(error_payload) if error_payload is not None else None,
        "claimed_until": claimed_until,
        "dispatch_id": dispatch_id,
        "worker_message_id": worker_message_id,
        "created_at": created_timestamp,
        "updated_at": updated_timestamp,
    }


def create_incident_step(
    incident_id: str,
    *,
    kind: IncidentStepKind = IncidentStepKind.ANALYSIS,
    actor_type: IncidentStepActorType = IncidentStepActorType.AGENT,
    state: IncidentStepState = IncidentStepState.PENDING,
    input_payload: Any | None = None,
    payload: dict[str, Any] | None = None,
    max_attempts: int = 3,
) -> str:
    step_id = f"step-{str(uuid.uuid4())[:8]}"
    item = build_incident_step_item(
        incident_id,
        step_id=step_id,
        kind=kind,
        actor_type=actor_type,
        state=state,
        input_payload=input_payload,
        payload=payload,
        max_attempts=max_attempts,
    )
    get_incident_steps_table().put_item(Item=item)
    return step_id


def get_incident_step(step_id: str) -> IncidentStep | None:
    response = get_incident_steps_table().get_item(Key={"step_id": step_id})
    item = response.get("Item")
    if not item:
        return None
    return IncidentStep.model_validate(item)


def list_incident_steps(incident_id: str) -> list[IncidentStep]:
    response = get_incident_steps_table().query(
        IndexName="IncidentIdIndex",
        KeyConditionExpression=Key("incident_id").eq(incident_id),
    )
    items = response.get("Items", [])
    steps = [IncidentStep.model_validate(item) for item in items]
    return sorted(steps, key=lambda step: step.created_at)


def update_incident_step(
    step_id: str,
    *,
    state: str | IncidentStepState | None = None,
    attempt: int | None = None,
    next_run_at: str | None = None,
    result_payload: Any | None = None,
    error_payload: Any | None = None,
    claimed_until: str | None = None,
    dispatch_id: str | None = None,
    worker_message_id: str | None = None,
    clear_next_run_at: bool = False,
    clear_claimed_until: bool = False,
    clear_error_payload: bool = False,
    condition_expression=None,
):
    updates: list[str] = ["updated_at = :updated_at"]
    removes: list[str] = []
    values: dict[str, Any] = {":updated_at": _now_iso()}
    names: dict[str, str] = {}

    if state is not None:
        names["#state"] = "state"
        updates.append("#state = :state")
        values[":state"] = state.value if isinstance(state, IncidentStepState) else state

    if attempt is not None:
        updates.append("attempt = :attempt")
        values[":attempt"] = attempt

    if next_run_at is not None:
        updates.append("next_run_at = :next_run_at")
        values[":next_run_at"] = next_run_at

    if result_payload is not None:
        updates.append("result_payload = :result_payload")
        values[":result_payload"] = _serialize_payload(result_payload)

    if error_payload is not None:
        updates.append("error_payload = :error_payload")
        values[":error_payload"] = _serialize_payload(error_payload)

    if claimed_until is not None:
        updates.append("claimed_until = :claimed_until")
        values[":claimed_until"] = claimed_until

    if dispatch_id is not None:
        updates.append("dispatch_id = :dispatch_id")
        values[":dispatch_id"] = dispatch_id

    if worker_message_id is not None:
        updates.append("worker_message_id = :worker_message_id")
        values[":worker_message_id"] = worker_message_id

    if clear_next_run_at:
        removes.append("next_run_at")

    if clear_claimed_until:
        removes.append("claimed_until")

    if clear_error_payload:
        removes.append("error_payload")

    kwargs = {
        "Key": {"step_id": step_id},
        "UpdateExpression": "SET " + ", ".join(updates),
        "ExpressionAttributeValues": values,
        "ReturnValues": "UPDATED_NEW",
    }
    if removes:
        kwargs["UpdateExpression"] += " REMOVE " + ", ".join(removes)
    if names:
        kwargs["ExpressionAttributeNames"] = names
    if condition_expression is not None:
        kwargs["ConditionExpression"] = condition_expression

    return get_incident_steps_table().update_item(**kwargs)


def _conditional_step_update(
    step_id: str,
    *,
    condition_expression,
    state: str | IncidentStepState | None = None,
    attempt: int | None = None,
    next_run_at: str | None = None,
    result_payload: Any | None = None,
    error_payload: Any | None = None,
    claimed_until: str | None = None,
    dispatch_id: str | None = None,
    worker_message_id: str | None = None,
    clear_next_run_at: bool = False,
    clear_claimed_until: bool = False,
    clear_error_payload: bool = False,
) -> bool:
    try:
        update_incident_step(
            step_id,
            state=state,
            attempt=attempt,
            next_run_at=next_run_at,
            result_payload=result_payload,
            error_payload=error_payload,
            claimed_until=claimed_until,
            dispatch_id=dispatch_id,
            worker_message_id=worker_message_id,
            clear_next_run_at=clear_next_run_at,
            clear_claimed_until=clear_claimed_until,
            clear_error_payload=clear_error_payload,
            condition_expression=condition_expression,
        )
        return True
    except ClientError as exc:
        error_code = exc.response.get("Error", {}).get("Code")
        if error_code == "ConditionalCheckFailedException":
            return False
        raise


def mark_step_dispatched(
    step_id: str,
    *,
    attempt: int,
    dispatch_id: str,
    claimed_until: str,
    worker_message_id: str | None,
    expected_states: tuple[IncidentStepState, ...],
) -> bool:
    state_condition = None
    for expected_state in expected_states:
        current = Attr("state").eq(expected_state.value)
        state_condition = current if state_condition is None else (state_condition | current)

    condition = Attr("attempt").eq(attempt)
    if state_condition is not None:
        condition = condition & state_condition

    return _conditional_step_update(
        step_id,
        condition_expression=condition,
        state=IncidentStepState.QUEUED,
        dispatch_id=dispatch_id,
        worker_message_id=worker_message_id,
        claimed_until=claimed_until,
        clear_next_run_at=True,
    )


def mark_step_in_progress(step_id: str, *, attempt: int, dispatch_id: str) -> bool:
    condition = (
        Attr("attempt").eq(attempt)
        & Attr("dispatch_id").eq(dispatch_id)
        & (
            Attr("state").eq(IncidentStepState.QUEUED.value)
            | Attr("state").eq(IncidentStepState.IN_PROGRESS.value)
        )
    )
    return _conditional_step_update(
        step_id,
        condition_expression=condition,
        state=IncidentStepState.IN_PROGRESS,
    )


def mark_step_retry_scheduled(
    step_id: str,
    *,
    attempt: int,
    dispatch_id: str,
    next_attempt: int,
    next_run_at: str,
    error_payload: Any | None,
) -> bool:
    condition = (
        Attr("attempt").eq(attempt)
        & Attr("dispatch_id").eq(dispatch_id)
        & Attr("state").eq(IncidentStepState.IN_PROGRESS.value)
    )
    return _conditional_step_update(
        step_id,
        condition_expression=condition,
        state=IncidentStepState.RETRY_SCHEDULED,
        attempt=next_attempt,
        next_run_at=next_run_at,
        error_payload=error_payload,
        dispatch_id=dispatch_id,
        clear_claimed_until=True,
    )


def mark_step_failed(
    step_id: str,
    *,
    attempt: int,
    dispatch_id: str,
    error_payload: Any | None,
) -> bool:
    condition = (
        Attr("attempt").eq(attempt)
        & Attr("dispatch_id").eq(dispatch_id)
        & Attr("state").eq(IncidentStepState.IN_PROGRESS.value)
    )
    return _conditional_step_update(
        step_id,
        condition_expression=condition,
        state=IncidentStepState.FAILED,
        error_payload=error_payload,
        clear_claimed_until=True,
    )


def mark_step_completed(
    step_id: str,
    *,
    attempt: int,
    dispatch_id: str,
    result_payload: Any | None,
) -> bool:
    condition = (
        Attr("attempt").eq(attempt)
        & Attr("dispatch_id").eq(dispatch_id)
        & Attr("state").eq(IncidentStepState.IN_PROGRESS.value)
    )
    return _conditional_step_update(
        step_id,
        condition_expression=condition,
        state=IncidentStepState.COMPLETED,
        result_payload=result_payload,
        clear_claimed_until=True,
        clear_error_payload=True,
    )
