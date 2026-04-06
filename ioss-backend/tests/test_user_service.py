from unittest.mock import Mock

from app.models import UpdateUserProfileRequest, UserProfile
from app.services import user_service


def test_build_default_user_profile_uses_claims(sample_claims):
    profile = user_service.build_default_user_profile(sample_claims)

    assert profile.user_id == "user-123"
    assert profile.email == "user@example.com"
    assert profile.display_name == "Example User"
    assert profile.sms_opt_in is False
    assert profile.email_opt_in is False


def test_get_user_profile_returns_existing_record(sample_claims, monkeypatch):
    monkeypatch.setattr(
        user_service,
        "get_user_profile_item",
        Mock(return_value=UserProfile(user_id="user-123", email="saved@example.com")),
    )

    profile = user_service.get_user_profile(sample_claims)

    assert profile == UserProfile(user_id="user-123", email="saved@example.com")


def test_upsert_user_profile_merges_payload_and_claims(sample_claims, monkeypatch):
    put_profile = Mock()
    monkeypatch.setattr(user_service, "put_user_profile_item", put_profile)
    monkeypatch.setattr(
        user_service,
        "get_user_profile",
        Mock(
            return_value=UserProfile(
                user_id="user-123",
                created_at="2026-04-01T00:00:00Z",
                email="existing@example.com",
                display_name="Existing Name",
            )
        ),
    )

    payload = UpdateUserProfileRequest(
        display_name="Updated Name",
        phone_number="+14155550100",
        sms_opt_in=True,
        email_opt_in=True,
    )

    profile = user_service.upsert_user_profile(sample_claims, payload)

    assert profile.email == "user@example.com"
    assert profile.display_name == "Updated Name"
    assert profile.phone_number == "+14155550100"
    assert profile.created_at == "2026-04-01T00:00:00Z"
    put_profile.assert_called_once_with(profile)


def test_upsert_user_profile_preserves_omitted_fields(sample_claims, monkeypatch):
    monkeypatch.setattr(user_service, "put_user_profile_item", Mock())
    monkeypatch.setattr(
        user_service,
        "get_user_profile",
        Mock(
            return_value=UserProfile(
                user_id="user-123",
                created_at="2026-04-01T00:00:00Z",
                email="existing@example.com",
                display_name="Existing Name",
                phone_number="+14155550100",
                sms_opt_in=True,
                email_opt_in=True,
            )
        ),
    )

    profile = user_service.upsert_user_profile(
        sample_claims,
        UpdateUserProfileRequest(display_name="Updated Name"),
    )

    assert profile.display_name == "Updated Name"
    assert profile.phone_number == "+14155550100"
    assert profile.sms_opt_in is True
    assert profile.email_opt_in is True


def test_upsert_user_profile_allows_sms_opt_in_with_existing_phone(sample_claims, monkeypatch):
    monkeypatch.setattr(user_service, "put_user_profile_item", Mock())
    monkeypatch.setattr(
        user_service,
        "get_user_profile",
        Mock(
            return_value=UserProfile(
                user_id="user-123",
                created_at="2026-04-01T00:00:00Z",
                phone_number="+14155550100",
            )
        ),
    )

    profile = user_service.upsert_user_profile(
        sample_claims,
        UpdateUserProfileRequest(sms_opt_in=True),
    )

    assert profile.phone_number == "+14155550100"
    assert profile.sms_opt_in is True
