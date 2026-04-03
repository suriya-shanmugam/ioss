import uuid
from datetime import datetime, timezone
from typing import Any

from app.db.dynamo import get_incident_steps_table
from app.models.schemas import IncidentStepState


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


def get_incident_step(step_id: str) -> dict[str, Any] | None:
    response = get_incident_steps_table().get_item(Key={"step_id": step_id})
    return response.get("Item")
