import pytest
from pydantic import ValidationError

from app.models import UpdateUserProfileRequest
from app.models.grafana import GrafanaWebhook


def test_update_user_profile_normalizes_phone_number():
    payload = UpdateUserProfileRequest(phone_number="(415) 555-0100")

    assert payload.phone_number == "+4155550100"


@pytest.mark.parametrize("value", ["abcd", "+12", "1234567"])
def test_update_user_profile_rejects_invalid_phone_number(value):
    with pytest.raises(ValidationError):
        UpdateUserProfileRequest(phone_number=value)


def test_update_user_profile_allows_partial_sms_opt_in_request():
    payload = UpdateUserProfileRequest(sms_opt_in=True)

    assert payload.sms_opt_in is True
    assert payload.phone_number is None


def test_update_user_profile_requires_slack_user_id_when_opted_in():
    with pytest.raises(ValidationError):
        UpdateUserProfileRequest(slack_opt_in=True)


def test_update_user_profile_allows_partial_slack_opt_in_request_with_user_id():
    payload = UpdateUserProfileRequest(slack_opt_in=True, slack_user_id="U123456")

    assert payload.slack_opt_in is True
    assert payload.slack_user_id == "U123456"


def test_grafana_webhook_requires_at_least_one_alert():
    with pytest.raises(ValidationError):
        GrafanaWebhook.model_validate(
            {
                "receiver": "grafana",
                "status": "firing",
                "alerts": [],
            }
        )
