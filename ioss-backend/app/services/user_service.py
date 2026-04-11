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
        email = item.email or actor.email or ""
        display_name = item.display_name or actor.name or ""
        if email != item.email or display_name != item.display_name:
            profile = item.model_copy(
                update={
                    "email": email,
                    "display_name": display_name,
                    "updated_at": _now_iso(),
                }
            )
            put_user_profile_item(profile)
            return profile
        return item

    profile = build_default_user_profile(actor)
    put_user_profile_item(profile)
    return profile


def upsert_user_profile(actor: AuthenticatedUser, payload: UpdateUserProfileRequest) -> UserProfile:
    if not actor.sub:
        raise ValueError("AuthenticatedUser.sub is required")

    existing_profile = get_user_profile(actor)
    timestamp = _now_iso()
    provided_fields = payload.model_fields_set

    email = existing_profile.email
    if "email" in provided_fields:
        email = payload.email or ""
    elif actor.email:
        email = actor.email

    display_name = existing_profile.display_name
    if "display_name" in provided_fields:
        display_name = payload.display_name or ""
    elif actor.name:
        display_name = actor.name

    phone_number = existing_profile.phone_number
    if "phone_number" in provided_fields:
        phone_number = payload.phone_number

    slack_user_id = existing_profile.slack_user_id
    if "slack_user_id" in provided_fields:
        slack_user_id = payload.slack_user_id

    sms_opt_in = existing_profile.sms_opt_in
    if "sms_opt_in" in provided_fields:
        sms_opt_in = bool(payload.sms_opt_in)

    email_opt_in = existing_profile.email_opt_in
    if "email_opt_in" in provided_fields:
        email_opt_in = bool(payload.email_opt_in)

    slack_opt_in = existing_profile.slack_opt_in
    if "slack_opt_in" in provided_fields:
        slack_opt_in = bool(payload.slack_opt_in)

    if sms_opt_in and not phone_number:
        raise ValueError("phone_number is required when sms_opt_in is enabled")
    if slack_opt_in and not slack_user_id:
        raise ValueError("slack_user_id is required when slack_opt_in is enabled")

    profile = UserProfile(
        user_id=actor.sub,
        email=email,
        display_name=display_name,
        phone_number=phone_number,
        slack_user_id=slack_user_id,
        sms_opt_in=sms_opt_in,
        email_opt_in=email_opt_in,
        slack_opt_in=slack_opt_in,
        created_at=existing_profile.created_at or timestamp,
        updated_at=timestamp,
    )

    put_user_profile_item(profile)
    return profile
