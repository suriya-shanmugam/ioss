from boto3.dynamodb.conditions import Attr

from app.db.dynamo import get_team_memberships_table, get_teams_table, get_users_table
from app.models import Team, TeamMembership, UserProfile


def put_team_item(team: Team) -> None:
    get_teams_table().put_item(Item=team.model_dump(mode="json"))


def get_team_item(team_id: str) -> Team | None:
    response = get_teams_table().get_item(Key={"team_id": team_id})
    item = response.get("Item")
    if not item:
        return None
    return Team.model_validate(item)


def list_team_items() -> list[Team]:
    response = get_teams_table().scan()
    items = response.get("Items", [])
    return [Team.model_validate(item) for item in items]


def find_team_by_slug(slug: str) -> Team | None:
    response = get_teams_table().scan(FilterExpression=Attr("slug").eq(slug))
    items = response.get("Items", [])
    if not items:
        return None
    return Team.model_validate(items[0])


def put_team_membership_item(membership: TeamMembership) -> None:
    get_team_memberships_table().put_item(Item=membership.model_dump(mode="json"))


def get_team_membership_item(team_id: str, user_id: str) -> TeamMembership | None:
    response = get_team_memberships_table().get_item(Key={"team_id": team_id, "user_id": user_id})
    item = response.get("Item")
    if not item:
        return None
    return TeamMembership.model_validate(item)


def list_memberships_for_team(team_id: str) -> list[TeamMembership]:
    response = get_team_memberships_table().scan(FilterExpression=Attr("team_id").eq(team_id))
    items = response.get("Items", [])
    return [TeamMembership.model_validate(item) for item in items]


def list_memberships_for_user(user_id: str) -> list[TeamMembership]:
    response = get_team_memberships_table().scan(FilterExpression=Attr("user_id").eq(user_id))
    items = response.get("Items", [])
    return [TeamMembership.model_validate(item) for item in items]


def get_user_profile_for_member(user_id: str) -> UserProfile | None:
    response = get_users_table().get_item(Key={"user_id": user_id})
    item = response.get("Item")
    if not item:
        return None
    return UserProfile.model_validate(item)


def delete_team_item(team_id: str) -> None:
    get_teams_table().delete_item(Key={"team_id": team_id})


def delete_team_membership_item(team_id: str, user_id: str) -> None:
    get_team_memberships_table().delete_item(Key={"team_id": team_id, "user_id": user_id})
