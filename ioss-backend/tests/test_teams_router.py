from unittest.mock import Mock

from app.models import (
    CreateTeamRequest,
    GrafanaAlertCatalogEntry,
    TeamAlertOwnershipResponse,
    TeamDetail,
    TeamListResponse,
    UpdateTeamNotificationsRequest,
    UpdateTeamOnCallRequest,
)
from app.routers import teams


def test_get_teams_delegates_to_service(monkeypatch):
    monkeypatch.setattr(teams, "list_teams", Mock(return_value=TeamListResponse(items=[])))

    result = teams.get_teams(search="pay", current_user={"sub": "user-123"})

    assert result == TeamListResponse(items=[])
    teams.list_teams.assert_called_once_with({"sub": "user-123"}, search="pay")


def test_create_team_endpoint_returns_created_team(monkeypatch):
    team_detail = TeamDetail(
        team_id="team-1",
        name="Payments",
        slug="payments",
        description="Core APIs",
        created_by="user-123",
        is_member=True,
        member_count=1,
        members=[],
    )
    monkeypatch.setattr(teams, "create_team", Mock(return_value=team_detail))

    result = teams.create_team_endpoint(
        CreateTeamRequest(name="Payments"),
        current_user={"sub": "user-123"},
    )

    assert result == team_detail
    teams.create_team.assert_called_once()


def test_join_team_endpoint_returns_team_detail(monkeypatch):
    monkeypatch.setattr(
        teams,
        "join_team",
        Mock(
            return_value=TeamDetail(
                team_id="team-1",
                name="Payments",
                slug="payments",
                created_by="user-123",
                is_member=True,
                member_count=1,
                members=[],
            )
        ),
    )

    result = teams.join_team_endpoint("team-1", current_user={"sub": "user-123"})

    assert result.team_id == "team-1"
    teams.join_team.assert_called_once_with("team-1", {"sub": "user-123"})


def test_delete_team_endpoint_delegates_to_service(monkeypatch):
    monkeypatch.setattr(teams, "delete_team", Mock())

    result = teams.delete_team_endpoint("team-1", current_user={"sub": "user-123"})

    assert result is None
    teams.delete_team.assert_called_once_with("team-1", {"sub": "user-123"})


def test_leave_team_endpoint_delegates_to_service(monkeypatch):
    monkeypatch.setattr(teams, "leave_team", Mock())

    result = teams.leave_team_endpoint("team-1", current_user={"sub": "user-123"})

    assert result is None
    teams.leave_team.assert_called_once_with("team-1", {"sub": "user-123"})


def test_update_team_on_call_endpoint_delegates_to_service(monkeypatch):
    team_detail = TeamDetail(
        team_id="team-1",
        name="Payments",
        slug="payments",
        created_by="user-123",
        current_on_call_user_id="user-456",
        is_member=True,
        member_count=2,
        members=[],
    )
    monkeypatch.setattr(teams, "update_team_on_call", Mock(return_value=team_detail))

    result = teams.update_team_on_call_endpoint(
        "team-1",
        UpdateTeamOnCallRequest(user_id="user-456"),
        current_user={"sub": "user-123"},
    )

    assert result == team_detail
    teams.update_team_on_call.assert_called_once()


def test_update_team_notifications_endpoint_delegates_to_service(monkeypatch):
    team_detail = TeamDetail(
        team_id="team-1",
        name="Payments",
        slug="payments",
        created_by="user-123",
        slack_channel_id="C123456",
        is_member=True,
        member_count=2,
        members=[],
    )
    monkeypatch.setattr(teams, "update_team_notifications", Mock(return_value=team_detail))

    result = teams.update_team_notifications_endpoint(
        "team-1",
        UpdateTeamNotificationsRequest(slack_channel_id="C123456"),
        current_user={"sub": "user-123"},
    )

    assert result == team_detail
    teams.update_team_notifications.assert_called_once()


def test_get_team_alerts_endpoint_delegates_to_service(monkeypatch):
    response = TeamAlertOwnershipResponse(
        team_id="team-1",
        owned_alerts=[],
        missing_alerts=[],
    )
    monkeypatch.setattr(teams, "list_team_alerts", Mock(return_value=response))

    result = teams.get_team_alerts("team-1", current_user={"sub": "user-123"})

    assert result == response
    teams.list_team_alerts.assert_called_once_with("team-1", {"sub": "user-123"})


def test_claim_team_alert_endpoint_delegates_to_service(monkeypatch):
    response = TeamAlertOwnershipResponse(
        team_id="team-1",
        owned_alerts=[
            GrafanaAlertCatalogEntry(
                alert_key="rule-1",
                title="PodCrashLoopBackOff",
                alert_name="PodCrashLoopBackOff",
            )
        ],
        missing_alerts=[],
    )
    monkeypatch.setattr(teams, "claim_team_alert", Mock(return_value=response))

    result = teams.claim_team_alert_endpoint("team-1", "rule-1", current_user={"sub": "user-123"})

    assert result == response
    teams.claim_team_alert.assert_called_once_with("team-1", "rule-1", {"sub": "user-123"})


def test_unclaim_team_alert_endpoint_delegates_to_service(monkeypatch):
    response = TeamAlertOwnershipResponse(team_id="team-1", owned_alerts=[], missing_alerts=[])
    monkeypatch.setattr(teams, "unclaim_team_alert", Mock(return_value=response))

    result = teams.unclaim_team_alert_endpoint("team-1", "rule-1", current_user={"sub": "user-123"})

    assert result == response
    teams.unclaim_team_alert.assert_called_once_with("team-1", "rule-1", {"sub": "user-123"})
