from datetime import datetime, timezone

from app.models import AuthenticatedUser, UpdateUserProfileRequest, UserProfile
from app.repositories.users import (
    build_default_user_profile,
    get_user_profile_item,
    put_user_profile_item,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def get_user_profile(actor: AuthenticatedUser) -> UserProfile:
    if not actor.sub:
        raise ValueError("AuthenticatedUser.sub is required")

    item = get_user_profile_item(actor.sub)

    if item:
        return item

    return build_default_user_profile(actor)


def upsert_user_profile(actor: AuthenticatedUser, payload: UpdateUserProfileRequest) -> UserProfile:
    if not actor.sub:
        raise ValueError("AuthenticatedUser.sub is required")

    existing_profile = get_user_profile(actor)
    timestamp = _now_iso()

    profile = UserProfile(
        user_id=actor.sub,
        email=payload.email or actor.email or existing_profile.email,
        display_name=payload.display_name or actor.name or existing_profile.display_name,
        phone_number=payload.phone_number,
        sms_opt_in=payload.sms_opt_in,
        email_opt_in=payload.email_opt_in,
        created_at=existing_profile.created_at or timestamp,
        updated_at=timestamp,
    )

    put_user_profile_item(profile)
    return profile
