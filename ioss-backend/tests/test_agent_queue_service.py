from unittest.mock import Mock

import pytest
from ioss_common.workflow import AgentWorkMessage, IncidentStatus

from app.services import agent_queue_service


def test_enqueue_agent_work_requires_queue_url(stub_config, monkeypatch):
    stub_config.SQS_AGENT_WORK_QUEUE_URL = ""
    get_client = Mock()
    monkeypatch.setattr(agent_queue_service, "get_sqs_client", get_client)

    with pytest.raises(RuntimeError):
        agent_queue_service.enqueue_agent_work(
            "inc-123",
            "step-123",
            IncidentStatus.ANALYZING,
            attempt=1,
            dispatch_id="dispatch-123",
            input_payload={"status": "analyzing", "alert": {"receiver": "grafana"}},
            config=stub_config,
        )

    get_client.assert_not_called()


def test_enqueue_agent_work_sends_message(stub_config, monkeypatch):
    sqs_client = Mock()
    sqs_client.send_message.return_value = {"MessageId": "msg-123"}
    monkeypatch.setattr(agent_queue_service, "get_sqs_client", Mock(return_value=sqs_client))

    result = agent_queue_service.enqueue_agent_work(
        "inc-123",
        "step-123",
        IncidentStatus.ANALYZING,
        attempt=2,
        dispatch_id="dispatch-123",
        input_payload={"status": "analyzing", "alert": {"receiver": "grafana"}},
        config=stub_config,
    )

    assert result == "msg-123"
    kwargs = sqs_client.send_message.call_args.kwargs
    assert kwargs["QueueUrl"] == "https://sqs.example.com/agent-work"
    assert AgentWorkMessage.model_validate_json(kwargs["MessageBody"]) == AgentWorkMessage(
        incident_id="inc-123",
        step_id="step-123",
        status=IncidentStatus.ANALYZING,
        attempt=2,
        dispatch_id="dispatch-123",
        input_payload={"status": "analyzing", "alert": {"receiver": "grafana"}},
    )
