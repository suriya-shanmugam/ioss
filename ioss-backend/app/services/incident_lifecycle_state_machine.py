from dataclasses import dataclass
from enum import StrEnum

from ioss_common.workflow import AnalyzeDecision, ExecuteDecision, IncidentStatus, VerifyDecision

from app.models.schemas import IncidentStepKind


class IncidentLifecycleEvent(StrEnum):
    ANALYSIS_QUEUED = "analysis_queued"
    AGENT_STEP_FAILED = "agent_step_failed"
    ANALYZE_EXECUTE = "analyze_execute"
    ANALYZE_RESOLVE = "analyze_resolve"
    ANALYZE_ESCALATE = "analyze_escalate"
    REMEDIATION_APPROVED = "remediation_approved"
    REMEDIATION_REJECTED = "remediation_rejected"
    EXECUTE_VERIFY = "execute_verify"
    EXECUTE_ESCALATE = "execute_escalate"
    VERIFY_RESOLVE = "verify_resolve"
    VERIFY_REANALYZE = "verify_reanalyze"
    VERIFY_ESCALATE = "verify_escalate"
    IN_PROGRESS_LEASE_EXPIRED = "in_progress_lease_expired"


TERMINAL_INCIDENT_STATUSES = frozenset(
    {
        IncidentStatus.RESOLVED,
        IncidentStatus.ESCALATED,
        IncidentStatus.FAILED,
    }
)
ACTIVE_INCIDENT_STATUSES = frozenset(
    {
        IncidentStatus.NEW,
        IncidentStatus.ANALYZING,
        IncidentStatus.PENDING_APPROVAL,
        IncidentStatus.EXECUTING,
        IncidentStatus.VERIFYING,
    }
)
RUNNABLE_INCIDENT_STATUSES = frozenset(
    {
        IncidentStatus.ANALYZING,
        IncidentStatus.EXECUTING,
        IncidentStatus.VERIFYING,
    }
)
RUNNABLE_STEP_KIND_BY_STATUS = {
    IncidentStatus.ANALYZING: IncidentStepKind.ANALYSIS,
    IncidentStatus.EXECUTING: IncidentStepKind.EXECUTION,
    IncidentStatus.VERIFYING: IncidentStepKind.VERIFICATION,
}
INCIDENT_TRANSITIONS = {
    (IncidentStatus.NEW, IncidentLifecycleEvent.ANALYSIS_QUEUED): IncidentStatus.ANALYZING,
    (
        IncidentStatus.ANALYZING,
        IncidentLifecycleEvent.AGENT_STEP_FAILED,
    ): IncidentStatus.FAILED,
    (
        IncidentStatus.EXECUTING,
        IncidentLifecycleEvent.AGENT_STEP_FAILED,
    ): IncidentStatus.FAILED,
    (
        IncidentStatus.VERIFYING,
        IncidentLifecycleEvent.AGENT_STEP_FAILED,
    ): IncidentStatus.FAILED,
    (
        IncidentStatus.ANALYZING,
        IncidentLifecycleEvent.ANALYZE_EXECUTE,
    ): IncidentStatus.PENDING_APPROVAL,
    (
        IncidentStatus.ANALYZING,
        IncidentLifecycleEvent.ANALYZE_RESOLVE,
    ): IncidentStatus.RESOLVED,
    (
        IncidentStatus.ANALYZING,
        IncidentLifecycleEvent.ANALYZE_ESCALATE,
    ): IncidentStatus.ESCALATED,
    (
        IncidentStatus.PENDING_APPROVAL,
        IncidentLifecycleEvent.REMEDIATION_APPROVED,
    ): IncidentStatus.EXECUTING,
    (
        IncidentStatus.PENDING_APPROVAL,
        IncidentLifecycleEvent.REMEDIATION_REJECTED,
    ): IncidentStatus.ESCALATED,
    (
        IncidentStatus.EXECUTING,
        IncidentLifecycleEvent.EXECUTE_VERIFY,
    ): IncidentStatus.VERIFYING,
    (
        IncidentStatus.EXECUTING,
        IncidentLifecycleEvent.EXECUTE_ESCALATE,
    ): IncidentStatus.ESCALATED,
    (
        IncidentStatus.VERIFYING,
        IncidentLifecycleEvent.VERIFY_RESOLVE,
    ): IncidentStatus.RESOLVED,
    (
        IncidentStatus.VERIFYING,
        IncidentLifecycleEvent.VERIFY_REANALYZE,
    ): IncidentStatus.ANALYZING,
    (
        IncidentStatus.VERIFYING,
        IncidentLifecycleEvent.VERIFY_ESCALATE,
    ): IncidentStatus.ESCALATED,
    (
        IncidentStatus.ANALYZING,
        IncidentLifecycleEvent.IN_PROGRESS_LEASE_EXPIRED,
    ): IncidentStatus.ESCALATED,
    (
        IncidentStatus.EXECUTING,
        IncidentLifecycleEvent.IN_PROGRESS_LEASE_EXPIRED,
    ): IncidentStatus.ESCALATED,
    (
        IncidentStatus.VERIFYING,
        IncidentLifecycleEvent.IN_PROGRESS_LEASE_EXPIRED,
    ): IncidentStatus.ESCALATED,
}


@dataclass(frozen=True)
class VerifyTransition:
    next_status: IncidentStatus
    next_workflow_cycle_count: int
    cycle_limit_reached: bool = False


def _coerce_status(status: IncidentStatus | str) -> IncidentStatus:
    return status if isinstance(status, IncidentStatus) else IncidentStatus(status)


def initial_incident_status() -> IncidentStatus:
    return IncidentStatus.NEW


def is_active_incident_status(status: IncidentStatus | str) -> bool:
    return _coerce_status(status) in ACTIVE_INCIDENT_STATUSES


def is_terminal_incident_status(status: IncidentStatus | str) -> bool:
    return _coerce_status(status) in TERMINAL_INCIDENT_STATUSES


def step_kind_for_runnable_status(status: IncidentStatus) -> IncidentStepKind:
    try:
        return RUNNABLE_STEP_KIND_BY_STATUS[status]
    except KeyError as exc:
        raise ValueError(f"Unsupported runnable status: {status.value}") from exc


def transition_incident(
    current_status: IncidentStatus | str,
    event: IncidentLifecycleEvent,
) -> IncidentStatus:
    normalized_status = _coerce_status(current_status)
    try:
        return INCIDENT_TRANSITIONS[(normalized_status, event)]
    except KeyError as exc:
        raise ValueError(
            f"Unsupported incident transition current_status={normalized_status.value} "
            f"event={event.value}"
        ) from exc


def analyze_decision_event(decision: AnalyzeDecision) -> IncidentLifecycleEvent:
    decision_events = {
        AnalyzeDecision.EXECUTE: IncidentLifecycleEvent.ANALYZE_EXECUTE,
        AnalyzeDecision.RESOLVE: IncidentLifecycleEvent.ANALYZE_RESOLVE,
        AnalyzeDecision.ESCALATE: IncidentLifecycleEvent.ANALYZE_ESCALATE,
    }
    try:
        return decision_events[decision]
    except KeyError as exc:
        raise ValueError(f"Unsupported analyze decision: {decision}") from exc


def execute_decision_event(decision: ExecuteDecision) -> IncidentLifecycleEvent:
    decision_events = {
        ExecuteDecision.VERIFY: IncidentLifecycleEvent.EXECUTE_VERIFY,
        ExecuteDecision.ESCALATE: IncidentLifecycleEvent.EXECUTE_ESCALATE,
    }
    try:
        return decision_events[decision]
    except KeyError as exc:
        raise ValueError(f"Unsupported execute decision: {decision}") from exc


def verify_transition_for_decision(
    decision: VerifyDecision,
    *,
    workflow_cycle_count: int,
    max_analysis_cycles: int,
) -> VerifyTransition:
    if decision is VerifyDecision.RESOLVE:
        return VerifyTransition(
            next_status=transition_incident(
                IncidentStatus.VERIFYING,
                IncidentLifecycleEvent.VERIFY_RESOLVE,
            ),
            next_workflow_cycle_count=workflow_cycle_count,
        )
    if decision is VerifyDecision.ESCALATE:
        return VerifyTransition(
            next_status=transition_incident(
                IncidentStatus.VERIFYING,
                IncidentLifecycleEvent.VERIFY_ESCALATE,
            ),
            next_workflow_cycle_count=workflow_cycle_count,
        )
    if decision is not VerifyDecision.REANALYZE:
        raise ValueError(f"Unsupported verify decision: {decision}")

    next_cycle_count = workflow_cycle_count + 1
    if next_cycle_count > max_analysis_cycles:
        return VerifyTransition(
            next_status=transition_incident(
                IncidentStatus.VERIFYING,
                IncidentLifecycleEvent.VERIFY_ESCALATE,
            ),
            next_workflow_cycle_count=workflow_cycle_count,
            cycle_limit_reached=True,
        )
    return VerifyTransition(
        next_status=transition_incident(
            IncidentStatus.VERIFYING,
            IncidentLifecycleEvent.VERIFY_REANALYZE,
        ),
        next_workflow_cycle_count=next_cycle_count,
    )
