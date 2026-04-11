from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TeamRole(StrEnum):
    OWNER = "owner"
    MEMBER = "member"


class TeamMembershipState(StrEnum):
    ACTIVE = "active"


class Team(BaseModel):
    team_id: str
    name: str
    slug: str
    description: str = ""
    slack_channel_id: str | None = None
    created_by: str
    current_on_call_user_id: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class TeamMembership(BaseModel):
    team_id: str
    user_id: str
    role: TeamRole = TeamRole.MEMBER
    state: TeamMembershipState = TeamMembershipState.ACTIVE
    created_at: str | None = None
    updated_at: str | None = None


class CreateTeamRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=280)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if len(normalized) < 2:
            raise ValueError("name must be at least 2 characters")
        return normalized

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str) -> str:
        return " ".join(value.split()) if value else ""


class TeamSummary(BaseModel):
    team_id: str
    name: str
    slug: str
    description: str = ""
    member_count: int = 0
    is_member: bool = False
    membership_role: TeamRole | None = None
    membership_state: TeamMembershipState | None = None


class TeamListResponse(BaseModel):
    items: list[TeamSummary]


class TeamMemberSummary(BaseModel):
    user_id: str
    display_name: str = ""
    email: str = ""
    role: TeamRole
    state: TeamMembershipState


class TeamDetail(BaseModel):
    team_id: str
    name: str
    slug: str
    description: str = ""
    slack_channel_id: str | None = None
    created_by: str
    created_at: str | None = None
    updated_at: str | None = None
    is_member: bool = False
    membership_role: TeamRole | None = None
    membership_state: TeamMembershipState | None = None
    current_on_call_user_id: str | None = None
    current_on_call_member: TeamMemberSummary | None = None
    member_count: int = 0
    members: list[TeamMemberSummary] = Field(default_factory=list)


class UpdateTeamOnCallRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    user_id: str | None = None


class UpdateTeamNotificationsRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    slack_channel_id: str | None = None
