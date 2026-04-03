import pytest
from pydantic import ValidationError

from app.models.schemas import UpdateUserProfileRequest


def test_update_user_profile_normalizes_phone_number():
    payload = UpdateUserProfileRequest(phone_number="(415) 555-0100")

    assert payload.phone_number == "+4155550100"


@pytest.mark.parametrize("value", ["abcd", "+12", "1234567"])
def test_update_user_profile_rejects_invalid_phone_number(value):
    with pytest.raises(ValidationError):
        UpdateUserProfileRequest(phone_number=value)


def test_update_user_profile_requires_phone_when_sms_opt_in_enabled():
    with pytest.raises(ValidationError):
        UpdateUserProfileRequest(sms_opt_in=True)
