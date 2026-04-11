from unittest.mock import Mock

import pytest

from app.models import AlertOwnership, IncidentDetail, Team, UserProfile
from app.services import notification_service


def test_get_incident_skip_reason_for_missing_incident():
    assert notification_service._get_incident_skip_reason("inc-123", None) == "missing"


def test_get_incident_skip_reason_for_resolved_incident(sample_incident):
    sample_incident["status"] = "resolved"
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})

    assert notification_service._get_incident_skip_reason("inc-123", incident) == "resolved"


def test_resolve_incident_email_recipients_returns_opted_in_on_call(sample_incident, monkeypatch):
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})
    monkeypatch.setattr(
        notification_service,
        "list_alert_ownerships_for_alert",
        Mock(
            return_value=[AlertOwnership(alert_key="rule-123", team_id="team-1", created_by="u1")]
        ),
    )
    monkeypatch.setattr(
        notification_service,
        "get_team_item",
        Mock(
            return_value=Team(
                team_id="team-1",
                name="Platform",
                slug="platform",
                created_by="u1",
                current_on_call_user_id="user-456",
            )
        ),
    )
    monkeypatch.setattr(
        notification_service,
        "get_user_profile_item",
        Mock(
            return_value=UserProfile(
                user_id="user-456", email="oncall@example.com", email_opt_in=True
            )
        ),
    )

    result = notification_service._resolve_incident_email_recipients(incident)

    assert result == ["oncall@example.com"]


def test_resolve_incident_email_recipients_requires_email_opt_in(sample_incident, monkeypatch):
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})
    monkeypatch.setattr(
        notification_service,
        "_resolve_incident_owner_context",
        Mock(
            return_value=notification_service.IncidentOwnerContext(
                alert_key="rule-123",
                team=Team(team_id="team-1", name="Platform", slug="platform", created_by="u1"),
                on_call_profile=UserProfile(
                    user_id="user-456", email="oncall@example.com", email_opt_in=False
                ),
            )
        ),
    )

    result = notification_service._resolve_incident_email_recipients(incident)

    assert result == []


def test_resolve_incident_slack_target_mentions_opted_in_on_call(sample_incident, monkeypatch):
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})
    monkeypatch.setattr(
        notification_service,
        "_resolve_incident_owner_context",
        Mock(
            return_value=notification_service.IncidentOwnerContext(
                alert_key="rule-123",
                team=Team(
                    team_id="team-1",
                    name="Platform",
                    slug="platform",
                    created_by="u1",
                    current_on_call_user_id="user-456",
                    slack_channel_id="C123456",
                ),
                on_call_profile=UserProfile(
                    user_id="user-456", slack_user_id="U123456", slack_opt_in=True
                ),
            )
        ),
    )

    target = notification_service._resolve_incident_slack_target(incident)

    assert target is not None
    assert target.channel_id == "C123456"
    assert target.assignee_line == "On-call: <@U123456>"


def test_resolve_incident_slack_target_posts_without_mention_when_no_on_call(
    sample_incident, monkeypatch
):
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})
    monkeypatch.setattr(
        notification_service,
        "_resolve_incident_owner_context",
        Mock(
            return_value=notification_service.IncidentOwnerContext(
                alert_key="rule-123",
                team=Team(
                    team_id="team-1",
                    name="Platform",
                    slug="platform",
                    created_by="u1",
                    current_on_call_user_id=None,
                    slack_channel_id="C123456",
                ),
                on_call_profile=None,
            )
        ),
    )

    target = notification_service._resolve_incident_slack_target(incident)

    assert target is not None
    assert target.assignee_line == "No on-call user is configured for this incident."


def test_resolve_incident_slack_target_posts_without_mention_when_on_call_not_opted_in(
    sample_incident, monkeypatch
):
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})
    monkeypatch.setattr(
        notification_service,
        "_resolve_incident_owner_context",
        Mock(
            return_value=notification_service.IncidentOwnerContext(
                alert_key="rule-123",
                team=Team(
                    team_id="team-1",
                    name="Platform",
                    slug="platform",
                    created_by="u1",
                    current_on_call_user_id="user-456",
                    slack_channel_id="C123456",
                ),
                on_call_profile=UserProfile(
                    user_id="user-456", slack_user_id="U123456", slack_opt_in=False
                ),
            )
        ),
    )

    target = notification_service._resolve_incident_slack_target(incident)

    assert target is not None
    assert target.assignee_line == "No on-call Slack recipient is configured for this incident."


def test_process_leased_incident_notification_completes_when_resolved_after_lease(
    sample_incident, stub_config, monkeypatch
):
    sample_incident["status"] = "resolved"
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})
    monkeypatch.setattr(notification_service, "get_incident_detail", Mock(return_value=incident))
    complete = Mock()
    monkeypatch.setattr(notification_service, "complete_incident_notification", complete)

    result = notification_service._process_leased_incident_notification(
        "inc-123", "owner", config=stub_config
    )

    assert result == "resolved"
    complete.assert_called_once_with("inc-123", "owner", [], [])


def test_process_leased_incident_notification_dispatches_email_and_slack(
    sample_incident, stub_config, monkeypatch
):
    stub_config.SLACK_NOTIFICATIONS_ENABLED = True
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})
    monkeypatch.setattr(notification_service, "get_incident_detail", Mock(return_value=incident))
    monkeypatch.setattr(
        notification_service,
        "_resolve_incident_email_recipients",
        Mock(return_value=["a@example.com"]),
    )
    monkeypatch.setattr(
        notification_service,
        "_resolve_incident_slack_target",
        Mock(
            return_value=notification_service.SlackNotificationTarget(
                channel_id="C123456",
                assignee_line="On-call: <@U123456>",
            )
        ),
    )
    send_email = Mock(return_value=1)
    send_slack = Mock(return_value=["C123456"])
    complete = Mock()
    monkeypatch.setattr(notification_service, "_send_incident_email_notifications", send_email)
    monkeypatch.setattr(notification_service, "_send_incident_slack_notification", send_slack)
    monkeypatch.setattr(notification_service, "complete_incident_notification", complete)

    result = notification_service._process_leased_incident_notification(
        "inc-123", "owner", config=stub_config
    )

    assert result == "sent"
    send_email.assert_called_once()
    send_slack.assert_called_once()
    complete.assert_called_once_with("inc-123", "owner", ["a@example.com"], ["C123456"])


def test_process_incident_notification_returns_disabled_when_all_channels_off(stub_config):
    stub_config.EMAIL_NOTIFICATIONS_ENABLED = False
    stub_config.SLACK_NOTIFICATIONS_ENABLED = False

    result = notification_service.process_incident_notification(
        "inc-123", "owner", config=stub_config
    )

    assert result == "disabled"


def test_process_incident_notification_returns_missing(stub_config, monkeypatch):
    monkeypatch.setattr(notification_service, "get_incident_detail", Mock(return_value=None))

    result = notification_service.process_incident_notification(
        "inc-123", "owner", config=stub_config
    )

    assert result == "missing"


def test_process_incident_notification_returns_already_processed(
    sample_incident, stub_config, monkeypatch
):
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})
    monkeypatch.setattr(notification_service, "get_incident_detail", Mock(return_value=incident))
    monkeypatch.setattr(
        notification_service, "acquire_incident_notification_lease", Mock(return_value=False)
    )

    result = notification_service.process_incident_notification(
        "inc-123", "owner", config=stub_config
    )

    assert result == "already_processed"


def test_process_incident_notification_releases_lease_on_error(
    sample_incident, stub_config, monkeypatch
):
    incident = IncidentDetail.model_validate({**sample_incident, "steps": []})
    monkeypatch.setattr(notification_service, "get_incident_detail", Mock(return_value=incident))
    monkeypatch.setattr(
        notification_service, "acquire_incident_notification_lease", Mock(return_value=True)
    )
    monkeypatch.setattr(
        notification_service,
        "_process_leased_incident_notification",
        Mock(side_effect=RuntimeError("send failed")),
    )
    release = Mock()
    monkeypatch.setattr(notification_service, "release_incident_notification_lease", release)

    with pytest.raises(RuntimeError, match="send failed"):
        notification_service.process_incident_notification("inc-123", "owner", config=stub_config)

    release.assert_called_once_with("inc-123", "owner")
