import re
import uuid
from datetime import datetime, timezone

from app.models import (
    AuthenticatedUser,
    CreateTeamRequest,
    Team,
    TeamDetail,
    TeamListResponse,
    TeamMembership,
    TeamMembershipState,
    TeamMemberSummary,
    TeamRole,
    TeamSummary,
    UpdateTeamNotificationsRequest,
    UpdateTeamOnCallRequest,
)
from app.repositories.teams import (
    delete_team_item,
    delete_team_membership_item,
    find_team_by_slug,
    get_team_item,
    get_team_membership_item,
    get_user_profile_for_member,
    list_memberships_for_team,
    list_memberships_for_user,
    list_team_items,
    put_team_item,
    put_team_membership_item,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _require_user_id(actor: AuthenticatedUser) -> str:
    if not actor.sub:
        raise ValueError("AuthenticatedUser.sub is required")
    return actor.sub


def slugify_team_name(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "team"


def _build_team_summary(
    team: Team, membership: TeamMembership | None, member_count: int
) -> TeamSummary:
    return TeamSummary(
        team_id=team.team_id,
        name=team.name,
        slug=team.slug,
        description=team.description,
        member_count=member_count,
        is_member=membership is not None and membership.state is TeamMembershipState.ACTIVE,
        membership_role=membership.role if membership else None,
        membership_state=membership.state if membership else None,
    )


def list_teams(actor: AuthenticatedUser, search: str | None = None) -> TeamListResponse:
    user_id = _require_user_id(actor)
    memberships = {item.team_id: item for item in list_memberships_for_user(user_id)}
    normalized_search = " ".join((search or "").lower().split())

    items = []
    for team in list_team_items():
        searchable = f"{team.name} {team.slug} {team.description}".lower()
        if normalized_search and normalized_search not in searchable:
            continue
        items.append(
            _build_team_summary(
                team,
                memberships.get(team.team_id),
                len(list_memberships_for_team(team.team_id)),
            )
        )

    items.sort(key=lambda item: (not item.is_member, item.name.lower()))
    return TeamListResponse(items=items)


def create_team(actor: AuthenticatedUser, payload: CreateTeamRequest) -> TeamDetail:
    user_id = _require_user_id(actor)
    slug = slugify_team_name(payload.name)
    if find_team_by_slug(slug):
        raise ValueError("A team with that name already exists")

    timestamp = _now_iso()
    team = Team(
        team_id=f"team-{uuid.uuid4().hex[:10]}",
        name=payload.name,
        slug=slug,
        description=payload.description,
        created_by=user_id,
        created_at=timestamp,
        updated_at=timestamp,
    )
    membership = TeamMembership(
        team_id=team.team_id,
        user_id=user_id,
        role=TeamRole.OWNER,
        state=TeamMembershipState.ACTIVE,
        created_at=timestamp,
        updated_at=timestamp,
    )

    put_team_item(team)
    put_team_membership_item(membership)

    return get_team_detail(team.team_id, actor)


def join_team(team_id: str, actor: AuthenticatedUser) -> TeamDetail:
    user_id = _require_user_id(actor)
    if not get_team_item(team_id):
        raise ValueError("Team not found")

    existing = get_team_membership_item(team_id, user_id)
    if not existing:
        timestamp = _now_iso()
        put_team_membership_item(
            TeamMembership(
                team_id=team_id,
                user_id=user_id,
                role=TeamRole.MEMBER,
                state=TeamMembershipState.ACTIVE,
                created_at=timestamp,
                updated_at=timestamp,
            )
        )

    return get_team_detail(team_id, actor)


def get_team_detail(team_id: str, actor: AuthenticatedUser) -> TeamDetail:
    user_id = _require_user_id(actor)
    team = get_team_item(team_id)
    if not team:
        raise ValueError("Team not found")

    memberships = list_memberships_for_team(team_id)
    viewer_membership = next((item for item in memberships if item.user_id == user_id), None)
    members = []
    for membership in sorted(
        memberships,
        key=lambda item: (item.role != TeamRole.OWNER, item.user_id),
    ):
        profile = get_user_profile_for_member(membership.user_id)
        members.append(
            TeamMemberSummary(
                user_id=membership.user_id,
                display_name=profile.display_name if profile else "",
                email=profile.email if profile else "",
                role=membership.role,
                state=membership.state,
            )
        )
    current_on_call_member = next(
        (member for member in members if member.user_id == team.current_on_call_user_id),
        None,
    )

    return TeamDetail(
        team_id=team.team_id,
        name=team.name,
        slug=team.slug,
        description=team.description,
        slack_channel_id=team.slack_channel_id,
        created_by=team.created_by,
        current_on_call_user_id=team.current_on_call_user_id,
        current_on_call_member=current_on_call_member,
        created_at=team.created_at,
        updated_at=team.updated_at,
        is_member=viewer_membership is not None
        and viewer_membership.state is TeamMembershipState.ACTIVE,
        membership_role=viewer_membership.role if viewer_membership else None,
        membership_state=viewer_membership.state if viewer_membership else None,
        member_count=len(memberships),
        members=members,
    )


def update_team_on_call(
    team_id: str, actor: AuthenticatedUser, payload: UpdateTeamOnCallRequest
) -> TeamDetail:
    user_id = _require_user_id(actor)
    team = get_team_item(team_id)
    if not team:
        raise ValueError("Team not found")

    membership = get_team_membership_item(team_id, user_id)
    if not membership or membership.role is not TeamRole.OWNER:
        raise ValueError("Only team owners can update on-call")

    next_on_call_user_id = payload.user_id
    if next_on_call_user_id:
        selected_membership = get_team_membership_item(team_id, next_on_call_user_id)
        if not selected_membership or selected_membership.state is not TeamMembershipState.ACTIVE:
            raise ValueError("On-call user must be an active team member")

    updated_team = team.model_copy(
        update={
            "current_on_call_user_id": next_on_call_user_id,
            "updated_at": _now_iso(),
        }
    )
    put_team_item(updated_team)
    return get_team_detail(team_id, actor)


def update_team_notifications(
    team_id: str, actor: AuthenticatedUser, payload: UpdateTeamNotificationsRequest
) -> TeamDetail:
    user_id = _require_user_id(actor)
    team = get_team_item(team_id)
    if not team:
        raise ValueError("Team not found")

    membership = get_team_membership_item(team_id, user_id)
    if not membership or membership.role is not TeamRole.OWNER:
        raise ValueError("Only team owners can update notifications")

    updated_team = team.model_copy(
        update={
            "slack_channel_id": payload.slack_channel_id,
            "updated_at": _now_iso(),
        }
    )
    put_team_item(updated_team)
    return get_team_detail(team_id, actor)


def delete_team(team_id: str, actor: AuthenticatedUser) -> None:
    user_id = _require_user_id(actor)
    if not get_team_item(team_id):
        raise ValueError("Team not found")

    membership = get_team_membership_item(team_id, user_id)
    if not membership or membership.role is not TeamRole.OWNER:
        raise ValueError("Only team owners can delete a team")

    for team_membership in list_memberships_for_team(team_id):
        delete_team_membership_item(team_id, team_membership.user_id)

    delete_team_item(team_id)


def leave_team(team_id: str, actor: AuthenticatedUser) -> None:
    user_id = _require_user_id(actor)
    if not get_team_item(team_id):
        raise ValueError("Team not found")

    membership = get_team_membership_item(team_id, user_id)
    if not membership:
        raise ValueError("You are not a member of this team")
    if membership.role is TeamRole.OWNER:
        raise ValueError("Team owners cannot leave their own team")

    delete_team_membership_item(team_id, user_id)
