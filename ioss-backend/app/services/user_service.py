from datetime import datetime, timezone
from typing import Any, Dict

from app.db.dynamo import get_users_table
from app.models.schemas import UpdateUserProfileRequest


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def build_default_user_profile(claims: Dict[str, Any]) -> Dict[str, Any]:
    now = _now_iso()
    return {
        "user_id": claims["sub"],
        "email": claims.get("email", ""),
        "display_name": claims.get("name", ""),
        "phone_number": None,
        "sms_opt_in": False,
        "email_opt_in": False,
        "created_at": now,
        "updated_at": now,
    }


def get_user_profile(claims: Dict[str, Any]) -> Dict[str, Any]:
    users_table = get_users_table()
    response = users_table.get_item(Key={"user_id": claims["sub"]})
    item = response.get("Item")

    if item:
        return item

    return build_default_user_profile(claims)


def upsert_user_profile(
    claims: Dict[str, Any], payload: UpdateUserProfileRequest
) -> Dict[str, Any]:
    users_table = get_users_table()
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

    users_table.put_item(Item=profile)
    return profile
