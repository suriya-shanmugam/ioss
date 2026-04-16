from datetime import datetime, timezone
from typing import Any

from boto3.dynamodb.conditions import Key
from ioss_common.workflow import AgentResultErrorPayload, StepInputPayload, StepResultPayload
from opentelemetry.propagate import inject
from pydantic import BaseModel

from app.db.dynamo import get_incident_step_attempts_table
from app.models import IncidentStepAttempt, IncidentStepState


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _serialize_payload(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", exclude_none=True)
    return value


def _serialize_attempt_item(item: IncidentStepAttempt | dict[str, Any]) -> dict[str, Any]:
    if isinstance(item, IncidentStepAttempt):
        return item.model_dump(mode="json", exclude_none=True)
    return item


def build_incident_step_attempt_item(
    *,
    step_id: str,
    attempt: int,
    incident_id: str,
    dispatch_id: str,
    workflow_status: str,
    step_state: str | IncidentStepState,
    input_payload: StepInputPayload | dict[str, Any],
    result_status: str | None = None,
    result_payload: StepResultPayload | dict[str, Any] | None = None,
    error_payload: AgentResultErrorPayload | dict[str, Any] | None = None,
    worker_id: str | None = None,
    langfuse_trace_id: str | None = None,
    langfuse_trace_url: str | None = None,
    claimed_until: str | None = None,
    started_at: str | None = None,
    finished_at: str | None = None,
    created_at: str | None = None,
    updated_at: str | None = None,
) -> dict[str, Any]:
    created_timestamp = created_at or _now_iso()
    updated_timestamp = updated_at or created_timestamp

    trace_context = {}
    inject(trace_context)

    return {
        "step_id": step_id,
        "attempt": attempt,
        "incident_id": incident_id,
        "dispatch_id": dispatch_id,
        "workflow_status": workflow_status,
        "step_state": step_state.value if isinstance(step_state, IncidentStepState) else step_state,
        "trace_context": trace_context,
        "result_status": result_status,
        "input_payload": _serialize_payload(input_payload),
        "result_payload": _serialize_payload(result_payload),
        "error_payload": _serialize_payload(error_payload),
        "worker_id": worker_id,
        "langfuse_trace_id": langfuse_trace_id,
        "langfuse_trace_url": langfuse_trace_url,
        "claimed_until": claimed_until,
        "started_at": started_at,
        "finished_at": finished_at,
        "created_at": created_timestamp,
        "updated_at": updated_timestamp,
    }


def create_incident_step_attempt(
    *,
    step_id: str,
    attempt: int,
    incident_id: str,
    dispatch_id: str,
    workflow_status: str,
    step_state: str | IncidentStepState,
    input_payload: StepInputPayload | dict[str, Any],
    result_status: str | None = None,
    result_payload: StepResultPayload | dict[str, Any] | None = None,
    error_payload: AgentResultErrorPayload | dict[str, Any] | None = None,
    worker_id: str | None = None,
    langfuse_trace_id: str | None = None,
    langfuse_trace_url: str | None = None,
    claimed_until: str | None = None,
    started_at: str | None = None,
    finished_at: str | None = None,
) -> None:
    item = build_incident_step_attempt_item(
        step_id=step_id,
        attempt=attempt,
        incident_id=incident_id,
        dispatch_id=dispatch_id,
        workflow_status=workflow_status,
        step_state=step_state,
        input_payload=input_payload,
        result_status=result_status,
        result_payload=result_payload,
        error_payload=error_payload,
        worker_id=worker_id,
        langfuse_trace_id=langfuse_trace_id,
        langfuse_trace_url=langfuse_trace_url,
        claimed_until=claimed_until,
        started_at=started_at,
        finished_at=finished_at,
    )
    get_incident_step_attempts_table().put_item(Item=item)


def put_incident_step_attempt_item(item: IncidentStepAttempt | dict[str, Any]) -> None:
    get_incident_step_attempts_table().put_item(Item=_serialize_attempt_item(item))


def get_incident_step_attempt(step_id: str, attempt: int) -> IncidentStepAttempt | None:
    response = get_incident_step_attempts_table().get_item(
        Key={"step_id": step_id, "attempt": attempt}
    )
    item = response.get("Item")
    if not item:
        return None
    return IncidentStepAttempt.model_validate(item)


def list_incident_step_attempts(step_id: str) -> list[IncidentStepAttempt]:
    response = get_incident_step_attempts_table().query(
        KeyConditionExpression=Key("step_id").eq(step_id),
        ScanIndexForward=True,
    )
    items = response.get("Items", [])
    return [IncidentStepAttempt.model_validate(item) for item in items]


def list_incident_step_attempts_for_incident(incident_id: str) -> list[IncidentStepAttempt]:
    response = get_incident_step_attempts_table().query(
        IndexName="IncidentIdIndex",
        KeyConditionExpression=Key("incident_id").eq(incident_id),
        ScanIndexForward=True,
    )
    items = response.get("Items", [])
    return [IncidentStepAttempt.model_validate(item) for item in items]


def update_incident_step_attempt(
    step_id: str,
    attempt: int,
    *,
    step_state: str | IncidentStepState | None = None,
    result_status: str | None = None,
    result_payload: StepResultPayload | dict[str, Any] | None = None,
    error_payload: AgentResultErrorPayload | dict[str, Any] | None = None,
    worker_id: str | None = None,
    langfuse_trace_id: str | None = None,
    langfuse_trace_url: str | None = None,
    claimed_until: str | None = None,
    started_at: str | None = None,
    finished_at: str | None = None,
    clear_claimed_until: bool = False,
) -> None:
    updates: list[str] = ["updated_at = :updated_at"]
    removes: list[str] = []
    values: dict[str, Any] = {":updated_at": _now_iso()}

    if step_state is not None:
        updates.append("step_state = :step_state")
        values[":step_state"] = (
            step_state.value if isinstance(step_state, IncidentStepState) else step_state
        )

    if result_status is not None:
        updates.append("result_status = :result_status")
        values[":result_status"] = result_status

    if result_payload is not None:
        updates.append("result_payload = :result_payload")
        values[":result_payload"] = _serialize_payload(result_payload)

    if error_payload is not None:
        updates.append("error_payload = :error_payload")
        values[":error_payload"] = _serialize_payload(error_payload)

    if worker_id is not None:
        updates.append("worker_id = :worker_id")
        values[":worker_id"] = worker_id

    if langfuse_trace_id is not None:
        updates.append("langfuse_trace_id = :langfuse_trace_id")
        values[":langfuse_trace_id"] = langfuse_trace_id

    if langfuse_trace_url is not None:
        updates.append("langfuse_trace_url = :langfuse_trace_url")
        values[":langfuse_trace_url"] = langfuse_trace_url

    if claimed_until is not None:
        updates.append("claimed_until = :claimed_until")
        values[":claimed_until"] = claimed_until

    if started_at is not None:
        updates.append("started_at = :started_at")
        values[":started_at"] = started_at

    if finished_at is not None:
        updates.append("finished_at = :finished_at")
        values[":finished_at"] = finished_at

    update_expression = "SET " + ", ".join(updates)
    if clear_claimed_until:
        removes.append("claimed_until")
    if removes:
        update_expression += " REMOVE " + ", ".join(removes)

    get_incident_step_attempts_table().update_item(
        Key={"step_id": step_id, "attempt": attempt},
        UpdateExpression=update_expression,
        ExpressionAttributeValues=values,
        ReturnValues="UPDATED_NEW",
    )


def scan_all_incident_step_attempts() -> list[dict[str, Any]]:
    table = get_incident_step_attempts_table()
    response = table.scan()
    items = response.get("Items", [])
    while response.get("LastEvaluatedKey"):
        response = table.scan(ExclusiveStartKey=response["LastEvaluatedKey"])
        items.extend(response.get("Items", []))
    return items


def delete_incident_step_attempts(attempts: list[dict[str, Any]]) -> None:
    with get_incident_step_attempts_table().batch_writer() as batch:
        for attempt in attempts:
            batch.delete_item(Key={"step_id": attempt["step_id"], "attempt": attempt["attempt"]})


def put_incident_step_attempt_items(items: list[dict[str, Any]]) -> None:
    with get_incident_step_attempts_table().batch_writer() as batch:
        for item in items:
            batch.put_item(Item=item)
