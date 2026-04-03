from unittest.mock import Mock

from app.models.schemas import (
    AnalyzeAgentResultMessage,
    ExecuteAgentResultMessage,
    IncidentStatus,
    IncidentStepState,
)
from app.services import agent_workflow_service


def test_enqueue_incident_for_analysis_creates_step_and_updates_incident(
    sample_webhook, stub_config, monkeypatch
):
    monkeypatch.setattr(
        agent_workflow_service, "create_incident_in_db", Mock(return_value="inc-123")
    )
    monkeypatch.setattr(
        agent_workflow_service, "create_incident_step", Mock(return_value="step-123")
    )
    monkeypatch.setattr(agent_workflow_service, "enqueue_agent_work", Mock(return_value="msg-123"))
    update_step = Mock()
    update_incident = Mock()
    monkeypatch.setattr(agent_workflow_service, "update_incident_step", update_step)
    monkeypatch.setattr(agent_workflow_service, "update_incident_status", update_incident)

    incident_id = agent_workflow_service.enqueue_incident_for_analysis(
        sample_webhook, config=stub_config
    )

    assert incident_id == "inc-123"
    update_step.assert_called_once_with(
        "step-123",
        state=IncidentStepState.QUEUED,
        worker_message_id="msg-123",
    )
    update_incident.assert_called_once_with(
        "inc-123",
        status=IncidentStatus.ANALYZING,
        last_step_summary="Analysis queued.",
        last_error="",
    )


def test_process_agent_result_message_moves_analyzing_to_executing(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value={"incident_id": "inc-123", "status": "analyzing"}),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(
            return_value={
                "step_id": "step-123",
                "incident_id": "inc-123",
                "attempt": 1,
                "max_attempts": 3,
                "state": "queued",
            }
        ),
    )
    update_step = Mock()
    create_followup = Mock()
    monkeypatch.setattr(agent_workflow_service, "update_incident_step", update_step)
    monkeypatch.setattr(agent_workflow_service, "_create_and_queue_followup_step", create_followup)

    agent_workflow_service.process_agent_result_message(
        AnalyzeAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "analyzing",
                "attempt": 1,
                "result_status": "completed",
                "result_payload": {
                    "summary": "Need restart",
                    "decision": "execute",
                    "execution_payload": {
                        "action_type": "restart_deployment",
                        "params": {"deployment_name": "api"},
                    },
                },
            }
        )
    )

    assert update_step.call_args_list[0].kwargs == {"state": IncidentStepState.IN_PROGRESS}
    assert update_step.call_args_list[1].kwargs == {
        "state": IncidentStepState.COMPLETED,
        "result_payload": {
            "summary": "Need restart",
            "decision": "execute",
            "execution_payload": {
                "action_type": "restart_deployment",
                "params": {"deployment_name": "api"},
            },
        },
        "error_payload": None,
    }
    create_followup.assert_called_once_with(
        "inc-123",
        IncidentStatus.EXECUTING,
        {
            "status": "executing",
            "analysis": {
                "summary": "Need restart",
                "decision": "execute",
                "execution_payload": {
                    "action_type": "restart_deployment",
                    "params": {"deployment_name": "api"},
                },
            },
        },
        last_step_summary="Need restart",
    )


def test_process_agent_result_message_marks_failed_on_non_retryable_error(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value={"incident_id": "inc-123", "status": "analyzing"}),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(
            return_value={
                "step_id": "step-123",
                "incident_id": "inc-123",
                "attempt": 1,
                "max_attempts": 1,
                "state": "queued",
            }
        ),
    )
    update_step = Mock()
    update_incident = Mock()
    monkeypatch.setattr(agent_workflow_service, "update_incident_step", update_step)
    monkeypatch.setattr(agent_workflow_service, "update_incident_status", update_incident)

    agent_workflow_service.process_agent_result_message(
        AnalyzeAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "analyzing",
                "attempt": 1,
                "result_status": "failed",
                "error_payload": {"message": "boom", "retryable": False},
            }
        )
    )

    assert update_step.call_args_list[0].kwargs == {"state": IncidentStepState.IN_PROGRESS}
    assert update_step.call_args_list[1].kwargs == {
        "state": IncidentStepState.FAILED,
        "error_payload": {"message": "boom", "retryable": False},
    }
    update_incident.assert_called_once_with(
        "inc-123",
        status=IncidentStatus.FAILED,
        last_error="boom",
    )


def test_process_agent_result_message_moves_executing_to_verifying(monkeypatch):
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_detail",
        Mock(return_value={"incident_id": "inc-123", "status": "executing"}),
    )
    monkeypatch.setattr(
        agent_workflow_service,
        "get_incident_step",
        Mock(
            return_value={
                "step_id": "step-123",
                "incident_id": "inc-123",
                "attempt": 1,
                "max_attempts": 3,
                "state": "queued",
            }
        ),
    )
    update_step = Mock()
    create_followup = Mock()
    monkeypatch.setattr(agent_workflow_service, "update_incident_step", update_step)
    monkeypatch.setattr(agent_workflow_service, "_create_and_queue_followup_step", create_followup)

    agent_workflow_service.process_agent_result_message(
        ExecuteAgentResultMessage.model_validate(
            {
                "incident_id": "inc-123",
                "step_id": "step-123",
                "status": "executing",
                "attempt": 1,
                "result_status": "completed",
                "result_payload": {
                    "summary": "Restart finished",
                    "decision": "verify",
                },
            }
        )
    )

    assert update_step.call_args_list[0].kwargs == {"state": IncidentStepState.IN_PROGRESS}
    assert update_step.call_args_list[1].kwargs == {
        "state": IncidentStepState.COMPLETED,
        "result_payload": {
            "summary": "Restart finished",
            "decision": "verify",
        },
        "error_payload": None,
    }
    create_followup.assert_called_once_with(
        "inc-123",
        IncidentStatus.VERIFYING,
        {
            "status": "verifying",
            "execution": {
                "summary": "Restart finished",
                "decision": "verify",
            },
        },
        last_step_summary="Restart finished",
    )
