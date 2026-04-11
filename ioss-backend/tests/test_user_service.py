from unittest.mock import Mock

import pytest

from app.models import UpdateUserProfileRequest, UserProfile
from app.services import user_service


def test_build_default_user_profile_uses_claims(sample_claims):
    profile = user_service.build_default_user_profile(sample_claims)

    assert profile.user_id == "user-123"
    assert profile.email == "user@example.com"
    assert profile.display_name == "Example User"
    assert profile.sms_opt_in is False
    assert profile.email_opt_in is False
    assert profile.slack_opt_in is False
    assert profile.slack_user_id is None


def test_get_user_profile_returns_existing_record(sample_claims, monkeypatch):
    put_profile = Mock()
    existing_profile = UserProfile(
        user_id="user-123",
        email="saved@example.com",
        display_name="Saved User",
    )
    monkeypatch.setattr(
        user_service,
        "get_user_profile_item",
        Mock(return_value=existing_profile),
    )
    monkeypatch.setattr(user_service, "put_user_profile_item", put_profile)

    profile = user_service.get_user_profile(sample_claims)

    assert profile == existing_profile
    put_profile.assert_not_called()


def test_get_user_profile_backfills_missing_identity_fields(sample_claims, monkeypatch):
    put_profile = Mock()
    monkeypatch.setattr(
        user_service,
        "get_user_profile_item",
        Mock(
            return_value=UserProfile(
                user_id="user-123",
                email="",
                display_name="",
                created_at="2026-04-01T00:00:00Z",
                updated_at="2026-04-01T00:00:00Z",
            )
        ),
    )
    monkeypatch.setattr(user_service, "put_user_profile_item", put_profile)

    profile = user_service.get_user_profile(sample_claims)

    assert profile.email == "user@example.com"
    assert profile.display_name == "Example User"
    assert profile.created_at == "2026-04-01T00:00:00Z"
    put_profile.assert_called_once_with(profile)


def test_get_user_profile_persists_default_record_when_missing(sample_claims, monkeypatch):
    put_profile = Mock()
    monkeypatch.setattr(user_service, "get_user_profile_item", Mock(return_value=None))
    monkeypatch.setattr(user_service, "put_user_profile_item", put_profile)

    profile = user_service.get_user_profile(sample_claims)

    assert profile.user_id == "user-123"
    assert profile.email == "user@example.com"
    assert profile.display_name == "Example User"
    put_profile.assert_called_once_with(profile)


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
        slack_user_id="U123456",
        sms_opt_in=True,
        email_opt_in=True,
        slack_opt_in=True,
    )

    profile = user_service.upsert_user_profile(sample_claims, payload)

    assert profile.email == "user@example.com"
    assert profile.display_name == "Updated Name"
    assert profile.phone_number == "+14155550100"
    assert profile.slack_user_id == "U123456"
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
                slack_user_id="U123456",
                sms_opt_in=True,
                email_opt_in=True,
                slack_opt_in=True,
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
    assert profile.slack_user_id == "U123456"
    assert profile.slack_opt_in is True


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
                slack_user_id="U123456",
            )
        ),
    )

    profile = user_service.upsert_user_profile(
        sample_claims,
        UpdateUserProfileRequest(sms_opt_in=True),
    )

    assert profile.phone_number == "+14155550100"
    assert profile.sms_opt_in is True


def test_upsert_user_profile_rejects_slack_opt_in_without_slack_user_id(sample_claims, monkeypatch):
    monkeypatch.setattr(user_service, "put_user_profile_item", Mock())
    monkeypatch.setattr(
        user_service,
        "get_user_profile",
        Mock(
            return_value=UserProfile(
                user_id="user-123",
                created_at="2026-04-01T00:00:00Z",
                slack_user_id=None,
                slack_opt_in=False,
            )
        ),
    )

    with pytest.raises(ValueError, match="slack_user_id is required"):
        user_service.upsert_user_profile(
            sample_claims,
            UpdateUserProfileRequest.model_construct(slack_opt_in=True),
        )
