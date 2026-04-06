from datetime import datetime, timezone
from typing import Any, Dict

from app.models.schemas import UpdateUserProfileRequest
from app.repositories.users import (
    build_default_user_profile,
    get_user_profile_item,
    put_user_profile_item,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def get_user_profile(claims: Dict[str, Any]) -> Dict[str, Any]:
    item = get_user_profile_item(claims["sub"])

    if item:
        return item

    return build_default_user_profile(claims)


def upsert_user_profile(
    claims: Dict[str, Any], payload: UpdateUserProfileRequest
) -> Dict[str, Any]:
    existing_profile = get_user_profile(claims)
    timestamp = _now_iso()

    profile = {
        "user_id": claims["sub"],
        "email": payload.email or claims.get("email", existing_profile.get("email", "")),
        "display_name": payload.display_name
        or claims.get("name", existing_profile.get("display_name", "")),
        "phone_number": payload.phone_number,
        "sms_opt_in": payload.sms_opt_in,
        "email_opt_in": payload.email_opt_in,
        "created_at": existing_profile.get("created_at", timestamp),
        "updated_at": timestamp,
    }

    put_user_profile_item(profile)
    return profile
