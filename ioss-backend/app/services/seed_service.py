import random
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from ioss_common.workflow import IncidentStatus

from app.db.dynamo import (
    get_incident_step_attempts_table,
    get_incident_steps_table,
    get_incidents_table,
)
from app.models.schemas import (
    IncidentStepActorType,
    IncidentStepKind,
    IncidentStepState,
    RemediationStatus,
)

ALERT_NAMES = [
    "HighCPUUsage",
    "PaymentsAPIHighErrorRate",
    "CheckoutServiceCrashLooping",
    "WorkerQueueBacklog",
    "InventoryLatencyHigh",
]
SEVERITIES = ["critical", "warning", "info"]
APPS = ["payments", "checkout", "inventory", "frontend", "worker"]
TEAMS = ["platform", "payments", "storefront", "sre"]
NAMESPACES = ["payments", "checkout", "default", "storefront"]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _incident_id() -> str:
    return f"inc-{uuid.uuid4().hex[:8]}"


def _step_id() -> str:
    return f"step-{uuid.uuid4().hex[:8]}"


def _dispatch_id() -> str:
    return f"dispatch-{uuid.uuid4().hex[:12]}"


def _random_choice(values: list[str]) -> str:
    return random.choice(values)


def _base_incident(status: IncidentStatus, created_at: datetime) -> dict[str, Any]:
    alert_name = _random_choice(ALERT_NAMES)
    severity = _random_choice(SEVERITIES)
    app = _random_choice(APPS)
    team = _random_choice(TEAMS)
    namespace = _random_choice(NAMESPACES)
    summary = f"{alert_name} detected for {app}"

    return {
        "incident_id": _incident_id(),
        "created_at": _iso(created_at),
        "updated_at": _iso(created_at + timedelta(minutes=random.randint(1, 45))),
        "status": status.value,
        "alert_name": alert_name,
        "severity": severity,
        "grafana_metadata": {
            "fingerprint": uuid.uuid4().hex[:12],
            "labels": {
                "alertname": alert_name,
                "severity": severity,
                "namespace": namespace,
                "app": app,
                "team": team,
                "environment": "dev",
                "pod": f"{app}-{uuid.uuid4().hex[:5]}",
            },
            "annotations": {
                "summary": summary,
                "description": f"Synthetic incident for {app} in {namespace}.",
                "runbook": "https://example.com/runbook",
            },
        },
        "workflow_cycle_count": random.randint(1, 2),
        "last_step_summary": summary,
        "last_error": "",
        "insights": [],
        "actions": [],
        "resolution_summary": "",
        "remediation": None,
    }


def _analysis_input(alert_name: str, severity: str) -> dict[str, Any]:
    return {
        "status": IncidentStatus.ANALYZING.value,
        "alert": {
            "receiver": "grafana",
            "status": "firing",
            "alerts": [{"labels": {"alertname": alert_name, "severity": severity}}],
        },
    }


def _execution_input(plan_payload: dict[str, Any], workflow_cycle_count: int) -> dict[str, Any]:
    return {
        "status": IncidentStatus.EXECUTING.value,
        "analysis": {
            "summary": plan_payload["summary"],
            "decision": "execute",
            "remediation_plan": plan_payload,
        },
        "workflow_cycle_count": workflow_cycle_count,
    }


def _verification_input(workflow_cycle_count: int) -> dict[str, Any]:
    return {
        "status": IncidentStatus.VERIFYING.value,
        "execution": {
            "summary": "Execution completed successfully.",
            "decision": "verify",
        },
        "workflow_cycle_count": workflow_cycle_count,
    }


def _runnable_step(
    *,
    incident_id: str,
    created_at: datetime,
    kind: IncidentStepKind,
    input_payload: dict[str, Any],
    state: IncidentStepState,
    result_payload: dict[str, Any] | None = None,
    attempt_count: int = 1,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    step_id = _step_id()
    step = {
        "step_id": step_id,
        "incident_id": incident_id,
        "kind": kind.value,
        "actor_type": IncidentStepActorType.AGENT.value,
        "state": state.value,
        "attempt": attempt_count,
        "max_attempts": 3,
        "next_run_at": None,
        "input_payload": input_payload,
        "payload": None,
        "result_payload": result_payload,
        "error_payload": None,
        "claimed_until": None,
        "dispatch_id": None,
        "worker_message_id": None,
        "created_at": _iso(created_at),
        "updated_at": _iso(created_at + timedelta(minutes=1)),
    }

    attempts = []
    for attempt in range(1, attempt_count + 1):
        dispatch_id = _dispatch_id()
        is_final_attempt = attempt == attempt_count
        step_state = state if is_final_attempt else IncidentStepState.RETRY_SCHEDULED
        result_status = (
            "completed" if is_final_attempt and state is IncidentStepState.COMPLETED else None
        )
        attempt_created = created_at + timedelta(seconds=attempt * 15)
        attempts.append(
            {
                "step_id": step_id,
                "attempt": attempt,
                "incident_id": incident_id,
                "dispatch_id": dispatch_id,
                "workflow_status": input_payload["status"],
                "step_state": step_state.value,
                "result_status": result_status,
                "input_payload": input_payload,
                "result_payload": result_payload if is_final_attempt and result_status else None,
                "error_payload": None,
                "worker_id": "seed-worker",
                "worker_message_id": f"msg-{uuid.uuid4().hex[:8]}",
                "claimed_until": _iso(attempt_created + timedelta(minutes=5)),
                "started_at": _iso(attempt_created),
                "finished_at": _iso(attempt_created + timedelta(seconds=20))
                if result_status
                else None,
                "created_at": _iso(attempt_created),
                "updated_at": _iso(attempt_created + timedelta(seconds=20)),
            }
        )
        if is_final_attempt:
            step["dispatch_id"] = dispatch_id
            step["worker_message_id"] = attempts[-1]["worker_message_id"]
            step["claimed_until"] = attempts[-1]["claimed_until"]

    return step, attempts


def _history_step(
    *,
    incident_id: str,
    created_at: datetime,
    kind: IncidentStepKind,
    actor_type: IncidentStepActorType,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return {
        "step_id": _step_id(),
        "incident_id": incident_id,
        "kind": kind.value,
        "actor_type": actor_type.value,
        "state": IncidentStepState.COMPLETED.value,
        "attempt": None,
        "max_attempts": None,
        "next_run_at": None,
        "input_payload": None,
        "payload": payload,
        "result_payload": None,
        "error_payload": None,
        "claimed_until": None,
        "dispatch_id": None,
        "worker_message_id": None,
        "created_at": _iso(created_at),
        "updated_at": _iso(created_at),
    }


def _plan_payload(app: str) -> dict[str, Any]:
    return {
        "summary": f"Restart the {app} deployment",
        "justification": f"Recent signals suggest {app} needs a restart.",
        "risk_summary": "A brief restart may cause short disruption.",
        "consequence_if_rejected": "Incident will remain unresolved and require escalation.",
        "execution_payload": {
            "action_type": "restart_deployment",
            "params": {"deployment_name": app, "namespace": "default"},
        },
    }


def _profile_pending_approval(
    created_at: datetime,
) -> tuple[dict[str, Any], list[dict], list[dict]]:
    incident = _base_incident(IncidentStatus.PENDING_APPROVAL, created_at)
    plan_payload = _plan_payload(incident["grafana_metadata"]["labels"]["app"])
    steps: list[dict[str, Any]] = []
    attempts: list[dict[str, Any]] = []
    analysis_step, analysis_attempts = _runnable_step(
        incident_id=incident["incident_id"],
        created_at=created_at,
        kind=IncidentStepKind.ANALYSIS,
        input_payload=_analysis_input(incident["alert_name"], incident["severity"]),
        state=IncidentStepState.COMPLETED,
        result_payload={
            "summary": plan_payload["summary"],
            "decision": "execute",
            "remediation_plan": plan_payload,
        },
    )
    steps.append(analysis_step)
    attempts.extend(analysis_attempts)
    plan_step = _history_step(
        incident_id=incident["incident_id"],
        created_at=created_at + timedelta(minutes=3),
        kind=IncidentStepKind.REMEDIATION_PLAN,
        actor_type=IncidentStepActorType.AGENT,
        payload=plan_payload,
    )
    steps.append(plan_step)
    incident["remediation"] = {
        "plan_step_id": plan_step["step_id"],
        "status": RemediationStatus.PROPOSED.value,
        "approved_at": None,
        "approved_by": None,
        "rejected_at": None,
        "rejected_by": None,
        "rejection_reason": None,
        "execution_step_id": None,
        "failure_reason": None,
    }
    incident["last_step_summary"] = plan_payload["summary"]
    return incident, steps, attempts


def _profile_executing(created_at: datetime) -> tuple[dict[str, Any], list[dict], list[dict]]:
    incident, steps, attempts = _profile_pending_approval(created_at)
    incident["status"] = IncidentStatus.EXECUTING.value
    incident["updated_at"] = _iso(created_at + timedelta(minutes=8))
    plan_step = next(
        step for step in steps if step["kind"] == IncidentStepKind.REMEDIATION_PLAN.value
    )
    approval_step = _history_step(
        incident_id=incident["incident_id"],
        created_at=created_at + timedelta(minutes=4),
        kind=IncidentStepKind.APPROVAL,
        actor_type=IncidentStepActorType.HUMAN,
        payload={"decision": "approved", "plan_step_id": plan_step["step_id"]},
    )
    steps.append(approval_step)
    execution_step, execution_attempts = _runnable_step(
        incident_id=incident["incident_id"],
        created_at=created_at + timedelta(minutes=5),
        kind=IncidentStepKind.EXECUTION,
        input_payload=_execution_input(plan_step["payload"], incident["workflow_cycle_count"]),
        state=IncidentStepState.IN_PROGRESS,
        result_payload=None,
        attempt_count=1,
    )
    steps.append(execution_step)
    attempts.extend(execution_attempts)
    incident["remediation"]["status"] = RemediationStatus.DISPATCHED.value
    incident["remediation"]["approved_at"] = _iso(created_at + timedelta(minutes=4))
    incident["remediation"]["approved_by"] = "seed-operator@example.com"
    incident["remediation"]["execution_step_id"] = execution_step["step_id"]
    return incident, steps, attempts


def _profile_resolved(created_at: datetime) -> tuple[dict[str, Any], list[dict], list[dict]]:
    incident, steps, attempts = _profile_executing(created_at)
    incident["status"] = IncidentStatus.RESOLVED.value
    incident["resolution_summary"] = "Synthetic incident resolved after restart."
    plan_step = next(
        step for step in steps if step["kind"] == IncidentStepKind.REMEDIATION_PLAN.value
    )
    execution_step = next(
        step for step in steps if step["kind"] == IncidentStepKind.EXECUTION.value
    )
    execution_step["state"] = IncidentStepState.COMPLETED.value
    execution_step["result_payload"] = {"summary": "Restart complete.", "decision": "verify"}
    verification_step, verification_attempts = _runnable_step(
        incident_id=incident["incident_id"],
        created_at=created_at + timedelta(minutes=7),
        kind=IncidentStepKind.VERIFICATION,
        input_payload=_verification_input(incident["workflow_cycle_count"]),
        state=IncidentStepState.COMPLETED,
        result_payload={"summary": "Service healthy.", "decision": "resolve"},
    )
    steps.append(verification_step)
    attempts.extend(verification_attempts)
    incident["last_step_summary"] = plan_step["payload"]["summary"]
    return incident, steps, attempts


def _profile_rejected(created_at: datetime) -> tuple[dict[str, Any], list[dict], list[dict]]:
    incident, steps, attempts = _profile_pending_approval(created_at)
    incident["status"] = IncidentStatus.ESCALATED.value
    incident["updated_at"] = _iso(created_at + timedelta(minutes=6))
    plan_step = next(
        step for step in steps if step["kind"] == IncidentStepKind.REMEDIATION_PLAN.value
    )
    steps.append(
        _history_step(
            incident_id=incident["incident_id"],
            created_at=created_at + timedelta(minutes=4),
            kind=IncidentStepKind.APPROVAL,
            actor_type=IncidentStepActorType.HUMAN,
            payload={
                "decision": "rejected",
                "plan_step_id": plan_step["step_id"],
                "reason": "Requires manual review",
            },
        )
    )
    steps.append(
        _history_step(
            incident_id=incident["incident_id"],
            created_at=created_at + timedelta(minutes=5),
            kind=IncidentStepKind.ESCALATION,
            actor_type=IncidentStepActorType.SYSTEM,
            payload={
                "reason": "remediation_rejected",
                "plan_step_id": plan_step["step_id"],
                "rejection_reason": "Requires manual review",
            },
        )
    )
    incident["remediation"]["status"] = RemediationStatus.REJECTED.value
    incident["remediation"]["rejected_at"] = _iso(created_at + timedelta(minutes=4))
    incident["remediation"]["rejected_by"] = "seed-operator@example.com"
    incident["remediation"]["rejection_reason"] = "Requires manual review"
    incident["last_error"] = "Requires manual review"
    incident["last_step_summary"] = "Remediation rejected and escalated."
    return incident, steps, attempts


def _profile_retrying(created_at: datetime) -> tuple[dict[str, Any], list[dict], list[dict]]:
    incident, steps, attempts = _profile_executing(created_at)
    execution_step = next(
        step for step in steps if step["kind"] == IncidentStepKind.EXECUTION.value
    )
    execution_step["state"] = IncidentStepState.RETRY_SCHEDULED.value
    execution_step["attempt"] = 2
    execution_step["next_run_at"] = _iso(created_at + timedelta(minutes=9))
    incident["last_error"] = "Previous execution attempt timed out."
    incident["last_step_summary"] = "Execution retry scheduled."
    retry_attempts = [
        attempt for attempt in attempts if attempt["step_id"] == execution_step["step_id"]
    ]
    attempts[:] = [
        attempt for attempt in attempts if attempt["step_id"] != execution_step["step_id"]
    ]
    step, new_attempts = _runnable_step(
        incident_id=incident["incident_id"],
        created_at=created_at + timedelta(minutes=5),
        kind=IncidentStepKind.EXECUTION,
        input_payload=execution_step["input_payload"],
        state=IncidentStepState.RETRY_SCHEDULED,
        result_payload=None,
        attempt_count=2,
    )
    execution_step.update(step)
    attempts.extend(new_attempts)
    _ = retry_attempts
    return incident, steps, attempts


PROFILE_BUILDERS = [
    _profile_pending_approval,
    _profile_executing,
    _profile_resolved,
    _profile_rejected,
    _profile_retrying,
]


def _scan_all_items(table) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    response = table.scan()
    items.extend(response.get("Items", []))
    while response.get("LastEvaluatedKey"):
        response = table.scan(ExclusiveStartKey=response["LastEvaluatedKey"])
        items.extend(response.get("Items", []))
    return items


def clear_incident_data() -> dict[str, int]:
    incidents_table = get_incidents_table()
    steps_table = get_incident_steps_table()
    attempts_table = get_incident_step_attempts_table()

    incidents = _scan_all_items(incidents_table)
    steps = _scan_all_items(steps_table)
    attempts = _scan_all_items(attempts_table)

    with incidents_table.batch_writer() as batch:
        for incident in incidents:
            batch.delete_item(Key={"incident_id": incident["incident_id"]})

    with steps_table.batch_writer() as batch:
        for step in steps:
            batch.delete_item(Key={"step_id": step["step_id"]})

    with attempts_table.batch_writer() as batch:
        for attempt in attempts:
            batch.delete_item(Key={"step_id": attempt["step_id"], "attempt": attempt["attempt"]})

    return {
        "deleted_incidents": len(incidents),
        "deleted_steps": len(steps),
        "deleted_attempts": len(attempts),
    }


def seed_incidents(count: int = 5) -> dict[str, Any]:
    incidents_table = get_incidents_table()
    steps_table = get_incident_steps_table()
    attempts_table = get_incident_step_attempts_table()

    created_ids: list[str] = []
    base_time = _now() - timedelta(hours=2)

    for index in range(count):
        created_at = base_time + timedelta(minutes=index * 11)
        builder = random.choice(PROFILE_BUILDERS)
        incident, steps, attempts = builder(created_at)
        incidents_table.put_item(Item=incident)
        for step in steps:
            steps_table.put_item(Item=step)
        for attempt in attempts:
            attempts_table.put_item(Item=attempt)
        created_ids.append(incident["incident_id"])

    return {"created_count": count, "incident_ids": created_ids}
