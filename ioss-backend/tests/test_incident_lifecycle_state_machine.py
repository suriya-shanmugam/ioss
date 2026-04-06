import pytest
from ioss_common.workflow import AnalyzeDecision, ExecuteDecision, IncidentStatus, VerifyDecision

from app.models.schemas import IncidentStepKind
from app.services.incident_lifecycle_state_machine import (
    IncidentLifecycleEvent,
    analyze_decision_event,
    execute_decision_event,
    is_active_incident_status,
    is_terminal_incident_status,
    step_kind_for_runnable_status,
    transition_incident,
    verify_transition_for_decision,
)


def test_transition_incident_returns_expected_next_status():
    assert (
        transition_incident(IncidentStatus.NEW, IncidentLifecycleEvent.ANALYSIS_QUEUED)
        is IncidentStatus.ANALYZING
    )
    assert (
        transition_incident(
            IncidentStatus.PENDING_APPROVAL,
            IncidentLifecycleEvent.REMEDIATION_APPROVED,
        )
        is IncidentStatus.EXECUTING
    )
    assert (
        transition_incident(
            IncidentStatus.EXECUTING,
            IncidentLifecycleEvent.EXECUTE_VERIFY,
        )
        is IncidentStatus.VERIFYING
    )


def test_transition_incident_rejects_unsupported_transition():
    with pytest.raises(ValueError, match="Unsupported incident transition"):
        transition_incident(IncidentStatus.RESOLVED, IncidentLifecycleEvent.EXECUTE_VERIFY)


def test_decision_helpers_map_to_transition_events():
    assert analyze_decision_event(AnalyzeDecision.EXECUTE) is IncidentLifecycleEvent.ANALYZE_EXECUTE
    assert (
        execute_decision_event(ExecuteDecision.ESCALATE) is IncidentLifecycleEvent.EXECUTE_ESCALATE
    )


def test_verify_transition_for_reanalyze_returns_next_analysis_cycle():
    transition = verify_transition_for_decision(
        VerifyDecision.REANALYZE,
        workflow_cycle_count=1,
        max_analysis_cycles=3,
    )

    assert transition.next_status is IncidentStatus.ANALYZING
    assert transition.next_workflow_cycle_count == 2
    assert transition.cycle_limit_reached is False


def test_verify_transition_for_reanalyze_escalates_when_cycle_limit_is_reached():
    transition = verify_transition_for_decision(
        VerifyDecision.REANALYZE,
        workflow_cycle_count=3,
        max_analysis_cycles=3,
    )

    assert transition.next_status is IncidentStatus.ESCALATED
    assert transition.next_workflow_cycle_count == 3
    assert transition.cycle_limit_reached is True


def test_status_and_step_kind_helpers():
    assert is_active_incident_status(IncidentStatus.ANALYZING) is True
    assert is_terminal_incident_status(IncidentStatus.ESCALATED) is True
    assert step_kind_for_runnable_status(IncidentStatus.VERIFYING) is IncidentStepKind.VERIFICATION
