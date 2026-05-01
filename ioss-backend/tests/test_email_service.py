from unittest.mock import Mock

import pytest

from app.models import IncidentDetail
from app.services import email_service


def test_incident_url_uses_frontend_base_url(stub_config):
    assert (
        email_service._incident_url("inc-123", config=stub_config)
        == "https://frontend.example.com/incidents/inc-123"
    )


def test_incident_url_returns_incident_id_without_frontend_base_url(stub_config):
    stub_config.FRONTEND_BASE_URL = ""

    assert email_service._incident_url("inc-123", config=stub_config) == "inc-123"


def test_build_incident_email_content_falls_back_to_description(stub_config, sample_incident):
    sample_incident["grafana_metadata"]["annotations"] = {"description": "Description only"}
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})

    subject, body = email_service.build_incident_email_content(incident, config=stub_config)

    assert subject == "[IOSS] Unresolved incident: HighCPUUsage"
    assert "Description only" in body
    assert "Severity:" not in body


def test_send_incident_notification_email_log_provider(stub_config, sample_incident, monkeypatch):
    get_ses_client = Mock()
    monkeypatch.setattr(email_service, "get_ses_client", get_ses_client)
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})

    email_service.send_incident_notification_email(
        "recipient@example.com", incident, config=stub_config
    )

    get_ses_client.assert_not_called()


def test_send_incident_notification_email_rejects_unknown_provider(stub_config, sample_incident):
    stub_config.EMAIL_PROVIDER = "smtp"
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})

    with pytest.raises(ValueError, match="Unsupported EMAIL_PROVIDER"):
        email_service.send_incident_notification_email(
            "recipient@example.com", incident, config=stub_config
        )


def test_send_incident_notification_email_requires_sender_for_ses(stub_config, sample_incident):
    stub_config.EMAIL_PROVIDER = "ses"
    stub_config.AWS_SES_FROM_EMAIL = ""
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})

    with pytest.raises(ValueError, match="AWS_SES_FROM_EMAIL must be configured"):
        email_service.send_incident_notification_email(
            "recipient@example.com", incident, config=stub_config
        )


def test_send_incident_notification_email_uses_ses(stub_config, sample_incident, monkeypatch):
    stub_config.EMAIL_PROVIDER = "ses"
    ses_client = Mock()
    monkeypatch.setattr(email_service, "get_ses_client", Mock(return_value=ses_client))
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})

    email_service.send_incident_notification_email(
        "recipient@example.com", incident, config=stub_config
    )

    ses_client.send_email.assert_called_once()
    kwargs = ses_client.send_email.call_args.kwargs
    assert kwargs["Destination"] == {"ToAddresses": ["recipient@example.com"]}
    assert kwargs["FromEmailAddress"] == "IOSS Alerts <alerts@example.com>"
