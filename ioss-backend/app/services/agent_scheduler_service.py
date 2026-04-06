from datetime import datetime, timezone

from boto3.dynamodb.conditions import Attr
from ioss_common.workflow import IncidentStatus

from app.config import settings
from app.db.dynamo import get_incident_steps_table
from app.models.schemas import IncidentStep, IncidentStepState
from app.services.agent_workflow_service import queue_existing_step
from app.services.incident_lifecycle_state_machine import (
    IncidentLifecycleEvent,
    is_terminal_incident_status,
    transition_incident,
)
from app.services.incident_service import get_incident_detail, update_incident_status
from app.services.incident_step_service import update_incident_step


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def list_due_retry_steps() -> list[IncidentStep]:
    now = _now_iso()
    table = get_incident_steps_table()
    scan_kwargs = {
        "FilterExpression": Attr("state").eq(IncidentStepState.RETRY_SCHEDULED.value)
        & Attr("next_run_at").exists()
        & Attr("next_run_at").lte(now)
    }

    items: list[dict] = []
    while True:
        response = table.scan(**scan_kwargs)
        items.extend(response.get("Items", []))
        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            break
        scan_kwargs["ExclusiveStartKey"] = last_key

    return [IncidentStep.model_validate(item) for item in items]


def list_stale_steps() -> list[IncidentStep]:
    now = _now_iso()
    table = get_incident_steps_table()
    scan_kwargs = {
        "FilterExpression": Attr("claimed_until").exists()
        & Attr("claimed_until").lte(now)
        & (
            Attr("state").eq(IncidentStepState.QUEUED.value)
            | Attr("state").eq(IncidentStepState.IN_PROGRESS.value)
        )
    }

    items: list[dict] = []
    while True:
        response = table.scan(**scan_kwargs)
        items.extend(response.get("Items", []))
        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            break
        scan_kwargs["ExclusiveStartKey"] = last_key

    return [IncidentStep.model_validate(item) for item in items]


def process_due_steps_once(config=settings) -> int:
    steps = list_due_retry_steps() + list_stale_steps()
    processed = 0

    for step in steps:
        incident = get_incident_detail(step.incident_id)
        if not incident:
            update_incident_step(
                step.step_id,
                state=IncidentStepState.CANCELLED,
                clear_claimed_until=True,
            )
            processed += 1
            continue

        status = IncidentStatus(incident["status"])
        if is_terminal_incident_status(status):
            update_incident_step(
                step.step_id,
                state=IncidentStepState.CANCELLED,
                clear_claimed_until=True,
            )
            processed += 1
            continue

        if step.state is IncidentStepState.IN_PROGRESS:
            update_incident_step(
                step.step_id,
                state=IncidentStepState.LEASE_EXPIRED,
                clear_claimed_until=True,
            )
            update_incident_status(
                step.incident_id,
                status=transition_incident(
                    status,
                    IncidentLifecycleEvent.IN_PROGRESS_LEASE_EXPIRED,
                ),
                last_step_summary=(
                    f"Escalated {status.value} step after in-progress lease expiry."
                ),
                last_error=(
                    "Agent step lease expired while in progress; automatic replay skipped "
                    "to avoid duplicate execution."
                ),
            )
            processed += 1
            continue

        queue_existing_step(
            step.incident_id,
            step.step_id,
            status,
            attempt=step.attempt,
            config=config,
        )
        update_incident_status(
            step.incident_id,
            last_step_summary=f"Requeued {status.value} step after retry/lease expiry.",
        )
        processed += 1

    return processed
