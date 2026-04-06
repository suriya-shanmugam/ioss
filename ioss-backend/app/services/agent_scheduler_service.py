from datetime import datetime, timezone

from ioss_common.workflow import IncidentStatus

from app.config import settings
from app.models.schemas import IncidentStepState
from app.repositories.incident_steps import (
    list_due_retry_steps,
    list_stale_steps,
    update_incident_step,
)
from app.repositories.incidents import get_incident_detail, update_incident_status
from app.services.agent_workflow_service import queue_existing_step
from app.services.incident_lifecycle_state_machine import (
    IncidentLifecycleEvent,
    is_terminal_incident_status,
    transition_incident,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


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
