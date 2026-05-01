from unittest.mock import Mock

import httpx
import pytest

from app.models import IncidentDetail
from app.services import slack_service


def test_build_incident_slack_text_includes_assignee_line(stub_config, sample_incident):
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})

    text = slack_service.build_incident_slack_text(
        incident, "On-call: <@U123456>", config=stub_config
    )

    assert "On-call: <@U123456>" in text
    assert "HighCPUUsage" in text
    assert "https://frontend.example.com/incidents/inc-12345678" in text
    assert "*Severity:*" not in text


def test_send_incident_notification_slack_message_posts_to_chat_post_message(
    stub_config, sample_incident, monkeypatch
):
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})
    response = Mock()
    response.json.return_value = {"ok": True, "ts": "123.456"}
    response.raise_for_status = Mock()
    client = Mock()
    client.post.return_value = response
    client_context = Mock()
    client_context.__enter__ = Mock(return_value=client)
    client_context.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(slack_service.httpx, "Client", Mock(return_value=client_context))

    slack_service.send_incident_notification_slack_message(
        "C123456",
        incident,
        "On-call: <@U123456>",
        config=stub_config,
    )

    client.post.assert_called_once()
    kwargs = client.post.call_args.kwargs
    assert kwargs["headers"]["Authorization"] == "Bearer xoxb-test-token"
    assert kwargs["json"]["channel"] == "C123456"
    assert "On-call: <@U123456>" in kwargs["json"]["text"]


def test_send_incident_notification_slack_message_raises_for_slack_api_error(
    stub_config, sample_incident, monkeypatch
):
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})
    response = Mock()
    response.json.return_value = {"ok": False, "error": "channel_not_found"}
    response.raise_for_status = Mock()
    client = Mock()
    client.post.return_value = response
    client_context = Mock()
    client_context.__enter__ = Mock(return_value=client)
    client_context.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(slack_service.httpx, "Client", Mock(return_value=client_context))

    with pytest.raises(ValueError, match="channel_not_found"):
        slack_service.send_incident_notification_slack_message(
            "C123456",
            incident,
            "No on-call user is configured for this incident.",
            config=stub_config,
        )


def test_send_incident_notification_slack_message_propagates_http_error(
    stub_config, sample_incident, monkeypatch
):
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})
    response = Mock()
    response.raise_for_status.side_effect = httpx.HTTPStatusError(
        "boom",
        request=Mock(),
        response=Mock(),
    )
    client = Mock()
    client.post.return_value = response
    client_context = Mock()
    client_context.__enter__ = Mock(return_value=client)
    client_context.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(slack_service.httpx, "Client", Mock(return_value=client_context))

    with pytest.raises(httpx.HTTPStatusError):
        slack_service.send_incident_notification_slack_message(
            "C123456",
            incident,
            "On-call: <@U123456>",
            config=stub_config,
        )
