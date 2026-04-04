import uuid
from datetime import datetime, timezone
from typing import Any

from boto3.dynamodb.conditions import Attr

from app.db.dynamo import get_incident_steps_table
from app.models.schemas import IncidentStep, IncidentStepState


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def create_incident_step(
    incident_id: str,
    *,
    input_payload: dict[str, Any] | None = None,
    max_attempts: int = 3,
) -> str:
    step_id = f"step-{str(uuid.uuid4())[:8]}"
    now = _now_iso()
    item = {
        "step_id": step_id,
        "incident_id": incident_id,
        "state": IncidentStepState.PENDING.value,
        "attempt": 1,
        "max_attempts": max_attempts,
        "next_run_at": None,
        "input_payload": input_payload or {},
        "result_payload": None,
        "error_payload": None,
        "claimed_until": None,
        "worker_message_id": None,
        "created_at": now,
        "updated_at": now,
    }
    get_incident_steps_table().put_item(Item=item)
    return step_id


def get_incident_step(step_id: str) -> IncidentStep | None:
    response = get_incident_steps_table().get_item(Key={"step_id": step_id})
    item = response.get("Item")
    if not item:
        return None
    return IncidentStep.model_validate(item)


def list_incident_steps(incident_id: str) -> list[IncidentStep]:
    response = get_incident_steps_table().scan(FilterExpression=Attr("incident_id").eq(incident_id))
    items = response.get("Items", [])
    steps = [IncidentStep.model_validate(item) for item in items]
    return sorted(steps, key=lambda step: step.created_at)


def update_incident_step(
    step_id: str,
    *,
    state: str | IncidentStepState | None = None,
    attempt: int | None = None,
    next_run_at: str | None = None,
    result_payload: dict[str, Any] | None = None,
    error_payload: dict[str, Any] | None = None,
    claimed_until: str | None = None,
    worker_message_id: str | None = None,
    clear_next_run_at: bool = False,
    clear_claimed_until: bool = False,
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
        values[":result_payload"] = result_payload

    if error_payload is not None:
        updates.append("error_payload = :error_payload")
        values[":error_payload"] = error_payload

    if claimed_until is not None:
        updates.append("claimed_until = :claimed_until")
        values[":claimed_until"] = claimed_until

    if worker_message_id is not None:
        updates.append("worker_message_id = :worker_message_id")
        values[":worker_message_id"] = worker_message_id

    if clear_next_run_at:
        removes.append("next_run_at")

    if clear_claimed_until:
        removes.append("claimed_until")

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

    return get_incident_steps_table().update_item(**kwargs)
