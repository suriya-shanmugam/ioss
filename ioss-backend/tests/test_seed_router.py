from unittest.mock import Mock

from app.routers import seed


def test_seed_incident_data_returns_created_count(monkeypatch):
    monkeypatch.setattr(
        seed, "seed_incidents", Mock(return_value={"created_count": 5, "incident_ids": ["inc-1"]})
    )

    result = seed.seed_incident_data(current_user={"sub": "user-123"})

    assert result == {"created_count": 5, "incident_ids": ["inc-1"]}
    seed.seed_incidents.assert_called_once_with(count=5)


def test_clear_seeded_incident_data_returns_deleted_counts(monkeypatch):
    monkeypatch.setattr(
        seed,
        "clear_incident_data",
        Mock(return_value={"deleted_incidents": 5, "deleted_steps": 12, "deleted_attempts": 7}),
    )

    result = seed.clear_seeded_incident_data(current_user={"sub": "user-123"})

    assert result == {
        "deleted_incidents": 5,
        "deleted_steps": 12,
        "deleted_attempts": 7,
    }
    seed.clear_incident_data.assert_called_once_with()
