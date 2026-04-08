from unittest.mock import Mock

from app.models import AlertCatalogSyncResponse, GrafanaAlertCatalogResponse
from app.routers import alerts


def test_get_alert_catalog_delegates_to_service(monkeypatch):
    response = GrafanaAlertCatalogResponse(items=[])
    monkeypatch.setattr(alerts, "list_alert_catalog", Mock(return_value=response))

    result = alerts.get_alert_catalog(current_user={"sub": "user-123"})

    assert result == response
    alerts.list_alert_catalog.assert_called_once_with({"sub": "user-123"})


def test_get_unowned_alerts_delegates_to_service(monkeypatch):
    response = GrafanaAlertCatalogResponse(items=[])
    monkeypatch.setattr(alerts, "list_unowned_alerts", Mock(return_value=response))

    result = alerts.get_unowned_alerts(current_user={"sub": "user-123"})

    assert result == response
    alerts.list_unowned_alerts.assert_called_once_with({"sub": "user-123"})


def test_sync_alert_catalog_delegates_to_service(monkeypatch):
    response = AlertCatalogSyncResponse(
        synced_at="2026-04-07T10:00:00Z",
        active_alert_count=3,
        missing_alert_count=1,
        total_catalog_count=4,
    )
    monkeypatch.setattr(alerts, "sync_grafana_alert_catalog", Mock(return_value=response))

    result = alerts.sync_alert_catalog(current_user={"sub": "user-123"})

    assert result == response
    alerts.sync_grafana_alert_catalog.assert_called_once_with({"sub": "user-123"})
