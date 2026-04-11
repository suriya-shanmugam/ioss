from unittest.mock import Mock

import pytest

from app.models import (
    CreateTeamRequest,
    Team,
    TeamMembership,
    TeamRole,
    UpdateTeamNotificationsRequest,
    UpdateTeamOnCallRequest,
    UserProfile,
)
from app.services import team_service


def test_slugify_team_name_normalizes_whitespace_and_punctuation():
    assert team_service.slugify_team_name("Payments & SRE") == "payments-sre"


def test_create_team_creates_owner_membership(sample_claims, monkeypatch):
    put_team_item = Mock()
    put_team_membership_item = Mock()
    monkeypatch.setattr(team_service, "find_team_by_slug", Mock(return_value=None))
    monkeypatch.setattr(team_service, "put_team_item", put_team_item)
    monkeypatch.setattr(team_service, "put_team_membership_item", put_team_membership_item)
    monkeypatch.setattr(
        team_service,
        "get_team_detail",
        Mock(return_value=Mock(team_id="team-1", is_member=True)),
    )

    result = team_service.create_team(
        sample_claims, CreateTeamRequest(name="Payments", description="Core APIs")
    )

    assert result.team_id == "team-1"
    created_team = put_team_item.call_args.args[0]
    created_membership = put_team_membership_item.call_args.args[0]
    assert created_team.slug == "payments"
    assert created_membership.role is TeamRole.OWNER
    assert created_membership.user_id == "user-123"


def test_create_team_rejects_duplicate_slug(sample_claims, monkeypatch):
    monkeypatch.setattr(
        team_service,
        "find_team_by_slug",
        Mock(
            return_value=Team(team_id="team-1", name="Payments", slug="payments", created_by="u1")
        ),
    )

    with pytest.raises(ValueError, match="already exists"):
        team_service.create_team(sample_claims, CreateTeamRequest(name="Payments"))


def test_list_teams_marks_existing_membership(sample_claims, monkeypatch):
    monkeypatch.setattr(
        team_service,
        "list_team_items",
        Mock(
            return_value=[
                Team(team_id="team-1", name="Payments", slug="payments", created_by="u1"),
                Team(team_id="team-2", name="Platform", slug="platform", created_by="u2"),
            ]
        ),
    )
    monkeypatch.setattr(
        team_service,
        "list_memberships_for_user",
        Mock(return_value=[TeamMembership(team_id="team-2", user_id="user-123")]),
    )
    monkeypatch.setattr(
        team_service,
        "list_memberships_for_team",
        Mock(side_effect=lambda team_id: [TeamMembership(team_id=team_id, user_id="member-1")]),
    )

    result = team_service.list_teams(sample_claims)

    assert [item.team_id for item in result.items] == ["team-2", "team-1"]
    assert result.items[0].is_member is True
    assert result.items[1].is_member is False


def test_get_team_detail_includes_member_profiles(sample_claims, monkeypatch):
    monkeypatch.setattr(
        team_service,
        "get_team_item",
        Mock(
            return_value=Team(
                team_id="team-1",
                name="Payments",
                slug="payments",
                description="Core APIs",
                slack_channel_id="C123456",
                created_by="user-123",
            )
        ),
    )
    monkeypatch.setattr(
        team_service,
        "list_memberships_for_team",
        Mock(
            return_value=[
                TeamMembership(team_id="team-1", user_id="user-123", role=TeamRole.OWNER),
                TeamMembership(team_id="team-1", user_id="user-456"),
            ]
        ),
    )
    monkeypatch.setattr(
        team_service,
        "get_user_profile_for_member",
        Mock(
            side_effect=[
                UserProfile(
                    user_id="user-123", display_name="Example User", email="owner@example.com"
                ),
                UserProfile(
                    user_id="user-456", display_name="Teammate", email="member@example.com"
                ),
            ]
        ),
    )

    result = team_service.get_team_detail("team-1", sample_claims)

    assert result.is_member is True
    assert result.member_count == 2
    assert result.members[0].display_name == "Example User"
    assert result.members[1].email == "member@example.com"
    assert result.slack_channel_id == "C123456"


def test_delete_team_requires_owner(sample_claims, monkeypatch):
    monkeypatch.setattr(
        team_service,
        "get_team_item",
        Mock(
            return_value=Team(team_id="team-1", name="Payments", slug="payments", created_by="u1")
        ),
    )
    monkeypatch.setattr(
        team_service,
        "get_team_membership_item",
        Mock(
            return_value=TeamMembership(team_id="team-1", user_id="user-123", role=TeamRole.MEMBER)
        ),
    )

    with pytest.raises(ValueError, match="Only team owners"):
        team_service.delete_team("team-1", sample_claims)


def test_delete_team_removes_team_and_memberships(sample_claims, monkeypatch):
    delete_team_item = Mock()
    delete_membership_item = Mock()
    monkeypatch.setattr(
        team_service,
        "get_team_item",
        Mock(
            return_value=Team(team_id="team-1", name="Payments", slug="payments", created_by="u1")
        ),
    )
    monkeypatch.setattr(
        team_service,
        "get_team_membership_item",
        Mock(
            return_value=TeamMembership(team_id="team-1", user_id="user-123", role=TeamRole.OWNER)
        ),
    )
    monkeypatch.setattr(
        team_service,
        "list_memberships_for_team",
        Mock(
            return_value=[
                TeamMembership(team_id="team-1", user_id="user-123", role=TeamRole.OWNER),
                TeamMembership(team_id="team-1", user_id="user-456", role=TeamRole.MEMBER),
            ]
        ),
    )
    monkeypatch.setattr(team_service, "delete_team_membership_item", delete_membership_item)
    monkeypatch.setattr(team_service, "delete_team_item", delete_team_item)

    team_service.delete_team("team-1", sample_claims)

    delete_membership_item.assert_any_call("team-1", "user-123")
    delete_membership_item.assert_any_call("team-1", "user-456")
    delete_team_item.assert_called_once_with("team-1")


def test_update_team_on_call_requires_owner(sample_claims, monkeypatch):
    monkeypatch.setattr(
        team_service,
        "get_team_item",
        Mock(
            return_value=Team(team_id="team-1", name="Payments", slug="payments", created_by="u1")
        ),
    )
    monkeypatch.setattr(
        team_service,
        "get_team_membership_item",
        Mock(
            return_value=TeamMembership(team_id="team-1", user_id="user-123", role=TeamRole.MEMBER)
        ),
    )

    with pytest.raises(ValueError, match="Only team owners"):
        team_service.update_team_on_call(
            "team-1", sample_claims, UpdateTeamOnCallRequest(user_id="user-456")
        )


def test_update_team_on_call_requires_active_team_member(sample_claims, monkeypatch):
    monkeypatch.setattr(
        team_service,
        "get_team_item",
        Mock(
            return_value=Team(team_id="team-1", name="Payments", slug="payments", created_by="u1")
        ),
    )
    monkeypatch.setattr(
        team_service,
        "get_team_membership_item",
        Mock(
            side_effect=[
                TeamMembership(team_id="team-1", user_id="user-123", role=TeamRole.OWNER),
                None,
            ]
        ),
    )

    with pytest.raises(ValueError, match="active team member"):
        team_service.update_team_on_call(
            "team-1", sample_claims, UpdateTeamOnCallRequest(user_id="user-456")
        )


def test_update_team_on_call_persists_selected_member(sample_claims, monkeypatch):
    put_team_item = Mock()
    monkeypatch.setattr(
        team_service,
        "get_team_item",
        Mock(
            return_value=Team(
                team_id="team-1",
                name="Payments",
                slug="payments",
                created_by="u1",
            )
        ),
    )
    monkeypatch.setattr(
        team_service,
        "get_team_membership_item",
        Mock(
            side_effect=[
                TeamMembership(team_id="team-1", user_id="user-123", role=TeamRole.OWNER),
                TeamMembership(team_id="team-1", user_id="user-456", role=TeamRole.MEMBER),
            ]
        ),
    )
    monkeypatch.setattr(team_service, "put_team_item", put_team_item)
    monkeypatch.setattr(
        team_service,
        "get_team_detail",
        Mock(return_value=Mock(team_id="team-1", current_on_call_user_id="user-456")),
    )

    result = team_service.update_team_on_call(
        "team-1", sample_claims, UpdateTeamOnCallRequest(user_id="user-456")
    )

    assert result.current_on_call_user_id == "user-456"
    updated_team = put_team_item.call_args.args[0]
    assert updated_team.current_on_call_user_id == "user-456"


def test_update_team_notifications_requires_owner(sample_claims, monkeypatch):
    monkeypatch.setattr(
        team_service,
        "get_team_item",
        Mock(
            return_value=Team(team_id="team-1", name="Payments", slug="payments", created_by="u1")
        ),
    )
    monkeypatch.setattr(
        team_service,
        "get_team_membership_item",
        Mock(
            return_value=TeamMembership(team_id="team-1", user_id="user-123", role=TeamRole.MEMBER)
        ),
    )

    with pytest.raises(ValueError, match="Only team owners can update notifications"):
        team_service.update_team_notifications(
            "team-1", sample_claims, UpdateTeamNotificationsRequest(slack_channel_id="C123456")
        )


def test_update_team_notifications_persists_slack_channel(sample_claims, monkeypatch):
    put_team_item = Mock()
    monkeypatch.setattr(
        team_service,
        "get_team_item",
        Mock(
            return_value=Team(
                team_id="team-1",
                name="Payments",
                slug="payments",
                created_by="u1",
            )
        ),
    )
    monkeypatch.setattr(
        team_service,
        "get_team_membership_item",
        Mock(
            return_value=TeamMembership(team_id="team-1", user_id="user-123", role=TeamRole.OWNER)
        ),
    )
    monkeypatch.setattr(team_service, "put_team_item", put_team_item)
    monkeypatch.setattr(
        team_service,
        "get_team_detail",
        Mock(return_value=Mock(team_id="team-1", slack_channel_id="C123456")),
    )

    result = team_service.update_team_notifications(
        "team-1", sample_claims, UpdateTeamNotificationsRequest(slack_channel_id="C123456")
    )

    assert result.slack_channel_id == "C123456"
    updated_team = put_team_item.call_args.args[0]
    assert updated_team.slack_channel_id == "C123456"


def test_leave_team_rejects_owner(sample_claims, monkeypatch):
    monkeypatch.setattr(
        team_service,
        "get_team_item",
        Mock(
            return_value=Team(team_id="team-1", name="Payments", slug="payments", created_by="u1")
        ),
    )
    monkeypatch.setattr(
        team_service,
        "get_team_membership_item",
        Mock(
            return_value=TeamMembership(team_id="team-1", user_id="user-123", role=TeamRole.OWNER)
        ),
    )

    with pytest.raises(ValueError, match="owners cannot leave"):
        team_service.leave_team("team-1", sample_claims)


def test_leave_team_removes_non_owner_membership(sample_claims, monkeypatch):
    delete_membership_item = Mock()
    monkeypatch.setattr(
        team_service,
        "get_team_item",
        Mock(
            return_value=Team(team_id="team-1", name="Payments", slug="payments", created_by="u1")
        ),
    )
    monkeypatch.setattr(
        team_service,
        "get_team_membership_item",
        Mock(
            return_value=TeamMembership(team_id="team-1", user_id="user-123", role=TeamRole.MEMBER)
        ),
    )
    monkeypatch.setattr(team_service, "delete_team_membership_item", delete_membership_item)

    team_service.leave_team("team-1", sample_claims)

    delete_membership_item.assert_called_once_with("team-1", "user-123")
