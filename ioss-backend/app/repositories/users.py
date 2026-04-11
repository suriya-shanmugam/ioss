from datetime import datetime, timezone

from boto3.dynamodb.conditions import Attr

from app.db.dynamo import get_users_table
from app.models import AuthenticatedUser, UserProfile


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def build_default_user_profile(actor: AuthenticatedUser) -> UserProfile:
    now = _now_iso()
    return UserProfile(
        user_id=actor.sub or "",
        email=actor.email or "",
        display_name=actor.name or "",
        phone_number=None,
        slack_user_id=None,
        sms_opt_in=False,
        email_opt_in=False,
        slack_opt_in=False,
        created_at=now,
        updated_at=now,
    )


def get_user_profile_item(user_id: str) -> UserProfile | None:
    response = get_users_table().get_item(Key={"user_id": user_id})
    item = response.get("Item")
    if not item:
        return None
    return UserProfile.model_validate(item)


def put_user_profile_item(profile: UserProfile) -> None:
    get_users_table().put_item(Item=profile.model_dump(mode="json"))


def list_email_notification_recipients() -> list[str]:
    users_table = get_users_table()
    recipients = []
    scan_kwargs = {
        "FilterExpression": Attr("email_opt_in").eq(True)
        & Attr("email").exists()
        & Attr("email").ne("")
    }

    while True:
        response = users_table.scan(**scan_kwargs)
        recipients.extend(item["email"] for item in response.get("Items", []))

        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            break

        scan_kwargs["ExclusiveStartKey"] = last_key

    return sorted(set(recipients))
