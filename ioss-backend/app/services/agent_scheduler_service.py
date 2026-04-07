from datetime import datetime, timezone

from opentelemetry import trace

from app.config import settings
from app.models import IncidentStepState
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
from app.tracing_utils import traced

tracer = trace.get_tracer(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@traced("process_due_steps_once")
def process_due_steps_once(config=settings) -> int:
    span = trace.get_current_span()
    steps = list_due_retry_steps() + list_stale_steps()
    processed = 0
    span.set_attribute("agent_scheduler.step_count", len(steps))

    for step in steps:
        with tracer.start_as_current_span(
            "process_due_step",
            attributes={
                "incident.id": step.incident_id,
                "step.id": step.step_id,
                "step.state": step.state.value,
                "step.attempt": step.attempt or 0,
            },
        ) as step_span:
            incident = get_incident_detail(step.incident_id)
            if not incident:
                step_span.set_attribute("scheduler.action", "cancel_missing_incident")
                update_incident_step(
                    step.step_id,
                    state=IncidentStepState.CANCELLED,
                    clear_claimed_until=True,
                )
                processed += 1
                continue

            status = incident.status
            step_span.set_attribute("incident.status", status.value)
            if is_terminal_incident_status(status):
                step_span.set_attribute("scheduler.action", "cancel_terminal_incident")
                update_incident_step(
                    step.step_id,
                    state=IncidentStepState.CANCELLED,
                    clear_claimed_until=True,
                )
                processed += 1
                continue

            if step.state is IncidentStepState.IN_PROGRESS:
                step_span.set_attribute("scheduler.action", "expire_in_progress_lease")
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

            step_span.set_attribute("scheduler.action", "requeue_step")
            queue_existing_step(
                step.incident_id,
                step.step_id,
                status,
                attempt=step.attempt or 1,
                config=config,
            )
            update_incident_status(
                step.incident_id,
                last_step_summary=f"Requeued {status.value} step after retry/lease expiry.",
            )
            processed += 1

    span.set_attribute("agent_scheduler.processed_count", processed)
    return processed
