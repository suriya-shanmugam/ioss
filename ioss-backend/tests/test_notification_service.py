from unittest.mock import Mock

import pytest

from app.models import IncidentDetail
from app.services import notification_service


def test_get_incident_skip_reason_for_missing_incident():
    assert notification_service._get_incident_skip_reason("inc-123", None) == "missing"


def test_get_incident_skip_reason_for_resolved_incident(sample_incident):
    sample_incident["status"] = "resolved"
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})

    assert notification_service._get_incident_skip_reason("inc-123", incident) == "resolved"


def test_send_incident_notifications_sends_to_each_recipient(
    sample_incident, stub_config, monkeypatch
):
    send_email = Mock()
    monkeypatch.setattr(notification_service, "send_incident_notification_email", send_email)

    count = notification_service._send_incident_notifications(
        sample_incident, ["a@example.com", "b@example.com"], config=stub_config
    )

    assert count == 2
    assert send_email.call_count == 2


def test_process_leased_incident_email_notification_completes_when_resolved_after_lease(
    sample_incident, stub_config, monkeypatch
):
    sample_incident["status"] = "resolved"
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})
    monkeypatch.setattr(notification_service, "get_incident_detail", Mock(return_value=incident))
    complete = Mock()
    monkeypatch.setattr(notification_service, "complete_incident_email_notification", complete)

    result = notification_service._process_leased_incident_email_notification(
        "inc-123", "owner", config=stub_config
    )

    assert result == "resolved"
    complete.assert_called_once_with("inc-123", "owner", 0)


def test_process_leased_incident_email_notification_sends_and_completes(
    sample_incident, stub_config, monkeypatch
):
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})
    monkeypatch.setattr(notification_service, "get_incident_detail", Mock(return_value=incident))
    monkeypatch.setattr(
        notification_service,
        "list_email_notification_recipients",
        Mock(return_value=["a@example.com"]),
    )
    monkeypatch.setattr(notification_service, "_send_incident_notifications", Mock(return_value=1))
    complete = Mock()
    monkeypatch.setattr(notification_service, "complete_incident_email_notification", complete)

    result = notification_service._process_leased_incident_email_notification(
        "inc-123", "owner", config=stub_config
    )

    assert result == "sent"
    complete.assert_called_once_with("inc-123", "owner", 1)


def test_process_incident_email_notification_returns_disabled(stub_config):
    stub_config.EMAIL_NOTIFICATIONS_ENABLED = False

    result = notification_service.process_incident_email_notification(
        "inc-123", "owner", config=stub_config
    )

    assert result == "disabled"


def test_process_incident_email_notification_returns_missing(stub_config, monkeypatch):
    monkeypatch.setattr(notification_service, "get_incident_detail", Mock(return_value=None))

    result = notification_service.process_incident_email_notification(
        "inc-123", "owner", config=stub_config
    )

    assert result == "missing"


def test_process_incident_email_notification_returns_already_processed(
    sample_incident, stub_config, monkeypatch
):
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})
    monkeypatch.setattr(notification_service, "get_incident_detail", Mock(return_value=incident))
    monkeypatch.setattr(
        notification_service, "acquire_incident_email_notification_lease", Mock(return_value=False)
    )

    result = notification_service.process_incident_email_notification(
        "inc-123", "owner", config=stub_config
    )

    assert result == "already_processed"


def test_process_incident_email_notification_releases_lease_on_error(
    sample_incident, stub_config, monkeypatch
):
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})
    monkeypatch.setattr(notification_service, "get_incident_detail", Mock(return_value=incident))
    monkeypatch.setattr(
        notification_service, "acquire_incident_email_notification_lease", Mock(return_value=True)
    )
    monkeypatch.setattr(
        notification_service,
        "_process_leased_incident_email_notification",
        Mock(side_effect=RuntimeError("send failed")),
    )
    release = Mock()
    monkeypatch.setattr(notification_service, "release_incident_email_notification_lease", release)

    with pytest.raises(RuntimeError, match="send failed"):
        notification_service.process_incident_email_notification(
            "inc-123", "owner", config=stub_config
        )

    release.assert_called_once_with("inc-123", "owner")
