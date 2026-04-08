from unittest.mock import Mock

import pytest

from app.models import AlertOwnership, GrafanaAlertCatalogEntry, TeamMembership, TeamRole
from app.services import alert_catalog_service


def test_sync_grafana_alert_catalog_marks_missing_entries(sample_claims, monkeypatch):
    put_entry = Mock()
    monkeypatch.setattr(
        alert_catalog_service,
        "_fetch_grafana_rules",
        Mock(
            return_value={
                "data": {
                    "groups": [
                        {
                            "name": "Kubernetes",
                            "folderTitle": "Platform",
                            "rules": [
                                {
                                    "name": "PodCrashLoopBackOff",
                                    "labels": {"alertname": "PodCrashLoopBackOff"},
                                    "annotations": {"summary": "Pods are crash looping"},
                                    "grafana_alert": {"uid": "rule-123"},
                                }
                            ],
                        }
                    ]
                }
            }
        ),
    )
    monkeypatch.setattr(
        alert_catalog_service,
        "list_grafana_alert_catalog_items",
        Mock(
            side_effect=[
                [
                    GrafanaAlertCatalogEntry(
                        alert_key="old-rule",
                        title="Old Alert",
                        alert_name="OldAlert",
                        present_in_grafana=True,
                    )
                ],
                [
                    GrafanaAlertCatalogEntry(
                        alert_key="rule-123",
                        rule_uid="rule-123",
                        title="PodCrashLoopBackOff",
                        alert_name="PodCrashLoopBackOff",
                        present_in_grafana=True,
                    ),
                    GrafanaAlertCatalogEntry(
                        alert_key="old-rule",
                        title="Old Alert",
                        alert_name="OldAlert",
                        present_in_grafana=False,
                    ),
                ],
            ]
        ),
    )
    monkeypatch.setattr(alert_catalog_service, "put_grafana_alert_catalog_item", put_entry)

    result = alert_catalog_service.sync_grafana_alert_catalog(sample_claims)

    assert result.active_alert_count == 1
    assert result.missing_alert_count == 1
    assert put_entry.call_count == 2
    assert put_entry.call_args_list[0].args[0].alert_key == "rule-123"
    assert put_entry.call_args_list[1].args[0].present_in_grafana is False


def test_list_unowned_alerts_filters_out_owned_entries(sample_claims, monkeypatch):
    monkeypatch.setattr(
        alert_catalog_service,
        "list_grafana_alert_catalog_items",
        Mock(
            return_value=[
                GrafanaAlertCatalogEntry(
                    alert_key="rule-1",
                    title="A",
                    alert_name="A",
                    present_in_grafana=True,
                ),
                GrafanaAlertCatalogEntry(
                    alert_key="rule-2",
                    title="B",
                    alert_name="B",
                    present_in_grafana=False,
                ),
                GrafanaAlertCatalogEntry(
                    alert_key="rule-3",
                    title="C",
                    alert_name="C",
                    present_in_grafana=True,
                ),
            ]
        ),
    )
    monkeypatch.setattr(
        alert_catalog_service,
        "list_alert_ownerships",
        Mock(return_value=[AlertOwnership(alert_key="rule-3", team_id="team-1", created_by="u1")]),
    )

    result = alert_catalog_service.list_unowned_alerts(sample_claims)

    assert [item.alert_key for item in result.items] == ["rule-1"]


def test_claim_team_alert_requires_owner(sample_claims, monkeypatch):
    monkeypatch.setattr(
        alert_catalog_service,
        "get_team_item",
        Mock(return_value=Mock(team_id="team-1")),
    )
    monkeypatch.setattr(
        alert_catalog_service,
        "get_team_membership_item",
        Mock(
            return_value=TeamMembership(team_id="team-1", user_id="user-123", role=TeamRole.MEMBER)
        ),
    )

    with pytest.raises(ValueError, match="Only team owners"):
        alert_catalog_service.claim_team_alert("team-1", "rule-1", sample_claims)


def test_claim_team_alert_persists_new_ownership(sample_claims, monkeypatch):
    put_ownership = Mock()
    monkeypatch.setattr(
        alert_catalog_service,
        "get_team_item",
        Mock(return_value=Mock(team_id="team-1")),
    )
    monkeypatch.setattr(
        alert_catalog_service,
        "get_team_membership_item",
        Mock(
            return_value=TeamMembership(team_id="team-1", user_id="user-123", role=TeamRole.OWNER)
        ),
    )
    monkeypatch.setattr(
        alert_catalog_service,
        "get_grafana_alert_catalog_item",
        Mock(
            return_value=GrafanaAlertCatalogEntry(
                alert_key="rule-1",
                title="PodCrashLoopBackOff",
                alert_name="PodCrashLoopBackOff",
                present_in_grafana=True,
            )
        ),
    )
    monkeypatch.setattr(
        alert_catalog_service, "list_alert_ownerships_for_alert", Mock(return_value=[])
    )
    monkeypatch.setattr(alert_catalog_service, "put_alert_ownership_item", put_ownership)
    monkeypatch.setattr(
        alert_catalog_service,
        "list_team_alerts",
        Mock(return_value=Mock(team_id="team-1", owned_alerts=[], missing_alerts=[])),
    )

    result = alert_catalog_service.claim_team_alert("team-1", "rule-1", sample_claims)

    assert result.team_id == "team-1"
    assert put_ownership.call_args.args[0].team_id == "team-1"
    assert put_ownership.call_args.args[0].alert_key == "rule-1"


def test_list_team_alerts_splits_owned_and_missing(sample_claims, monkeypatch):
    monkeypatch.setattr(
        alert_catalog_service,
        "get_team_item",
        Mock(return_value=Mock(team_id="team-1")),
    )
    monkeypatch.setattr(
        alert_catalog_service,
        "list_alert_ownerships_for_team",
        Mock(
            return_value=[
                AlertOwnership(alert_key="rule-1", team_id="team-1", created_by="u1"),
                AlertOwnership(alert_key="rule-2", team_id="team-1", created_by="u1"),
            ]
        ),
    )
    monkeypatch.setattr(
        alert_catalog_service,
        "list_grafana_alert_catalog_items",
        Mock(
            return_value=[
                GrafanaAlertCatalogEntry(
                    alert_key="rule-1",
                    title="Active Alert",
                    alert_name="Active Alert",
                    present_in_grafana=True,
                ),
                GrafanaAlertCatalogEntry(
                    alert_key="rule-2",
                    title="Missing Alert",
                    alert_name="Missing Alert",
                    present_in_grafana=False,
                ),
            ]
        ),
    )

    result = alert_catalog_service.list_team_alerts("team-1", sample_claims)

    assert [item.alert_key for item in result.owned_alerts] == ["rule-1"]
    assert [item.alert_key for item in result.missing_alerts] == ["rule-2"]
