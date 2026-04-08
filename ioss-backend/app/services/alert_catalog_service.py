from datetime import datetime, timezone

import httpx

from app.config import settings
from app.models import (
    AlertCatalogSyncResponse,
    AlertOwnership,
    AuthenticatedUser,
    GrafanaAlertCatalogEntry,
    GrafanaAlertCatalogResponse,
    TeamAlertOwnershipResponse,
    TeamRole,
)
from app.repositories.alert_catalog import (
    delete_alert_ownership_item,
    get_grafana_alert_catalog_item,
    list_alert_ownerships,
    list_alert_ownerships_for_alert,
    list_alert_ownerships_for_team,
    list_grafana_alert_catalog_items,
    put_alert_ownership_item,
    put_grafana_alert_catalog_item,
)
from app.repositories.teams import get_team_item, get_team_membership_item


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _require_user_id(actor: AuthenticatedUser) -> str:
    if not actor.sub:
        raise ValueError("AuthenticatedUser.sub is required")
    return actor.sub


def _require_team_owner(team_id: str, actor: AuthenticatedUser) -> str:
    user_id = _require_user_id(actor)
    membership = get_team_membership_item(team_id, user_id)
    if not membership or membership.role is not TeamRole.OWNER:
        raise ValueError("Only team owners can manage alert ownership")
    return user_id


def _require_grafana_config() -> tuple[str, str]:
    if not settings.GRAFANA_MCP_URL or not settings.GRAFANA_MCP_API_KEY:
        raise ValueError("Grafana API credentials are not configured")
    return settings.GRAFANA_MCP_URL, settings.GRAFANA_MCP_API_KEY


def _fetch_grafana_rules() -> dict:
    base_url, api_key = _require_grafana_config()
    url = f"{base_url.rstrip('/')}/api/prometheus/grafana/api/v1/rules"
    headers = {"Authorization": f"Bearer {api_key}"}
    with httpx.Client(timeout=30.0) as client:
        response = client.get(url, headers=headers)
        response.raise_for_status()
        return response.json()


def _normalize_catalog_entry(group: dict, rule: dict, synced_at: str) -> GrafanaAlertCatalogEntry:
    labels = {
        str(key): str(value)
        for key, value in (rule.get("labels") or {}).items()
        if value is not None
    }
    annotations = {
        str(key): str(value)
        for key, value in (rule.get("annotations") or {}).items()
        if value is not None
    }
    grafana_alert = rule.get("grafana_alert") or {}
    rule_uid = str(grafana_alert.get("uid") or rule.get("uid") or "")
    title = str(rule.get("name") or labels.get("alertname") or "Unnamed alert")
    alert_name = str(labels.get("alertname") or title)
    group_name = str(group.get("name") or "")
    folder_title = str(group.get("folderTitle") or group.get("file") or "")
    key_source = rule_uid or f"{folder_title}:{group_name}:{title}"

    return GrafanaAlertCatalogEntry(
        alert_key=key_source,
        rule_uid=rule_uid,
        title=title,
        alert_name=alert_name,
        folder_title=folder_title,
        group_name=group_name,
        labels=labels,
        annotations=annotations,
        grafana_url=str(rule.get("url") or grafana_alert.get("url") or ""),
        present_in_grafana=True,
        last_synced_at=synced_at,
        missing_since=None,
    )


def _normalize_rules_payload(payload: dict, synced_at: str) -> list[GrafanaAlertCatalogEntry]:
    groups = payload.get("data", {}).get("groups", [])
    entries: list[GrafanaAlertCatalogEntry] = []
    for group in groups:
        for rule in group.get("rules", []):
            entries.append(_normalize_catalog_entry(group, rule, synced_at))
    return entries


def sync_grafana_alert_catalog(_: AuthenticatedUser) -> AlertCatalogSyncResponse:
    synced_at = _now_iso()
    current_entries = _normalize_rules_payload(_fetch_grafana_rules(), synced_at)
    existing_by_key = {entry.alert_key: entry for entry in list_grafana_alert_catalog_items()}
    current_by_key = {entry.alert_key: entry for entry in current_entries}

    for entry in current_entries:
        put_grafana_alert_catalog_item(entry)

    for alert_key, existing in existing_by_key.items():
        if alert_key in current_by_key:
            continue
        put_grafana_alert_catalog_item(
            existing.model_copy(
                update={
                    "present_in_grafana": False,
                    "last_synced_at": synced_at,
                    "missing_since": existing.missing_since or synced_at,
                }
            )
        )

    final_entries = list_grafana_alert_catalog_items()
    return AlertCatalogSyncResponse(
        synced_at=synced_at,
        active_alert_count=sum(1 for entry in final_entries if entry.present_in_grafana),
        missing_alert_count=sum(1 for entry in final_entries if not entry.present_in_grafana),
        total_catalog_count=len(final_entries),
    )


def list_alert_catalog(_: AuthenticatedUser) -> GrafanaAlertCatalogResponse:
    items = sorted(
        list_grafana_alert_catalog_items(),
        key=lambda item: (not item.present_in_grafana, item.title.lower(), item.alert_key),
    )
    return GrafanaAlertCatalogResponse(items=items)


def list_unowned_alerts(_: AuthenticatedUser) -> GrafanaAlertCatalogResponse:
    owned_keys = {ownership.alert_key for ownership in list_alert_ownerships()}
    items = [
        entry
        for entry in list_grafana_alert_catalog_items()
        if entry.present_in_grafana and entry.alert_key not in owned_keys
    ]
    items.sort(key=lambda item: (item.title.lower(), item.alert_key))
    return GrafanaAlertCatalogResponse(items=items)


def list_team_alerts(team_id: str, actor: AuthenticatedUser) -> TeamAlertOwnershipResponse:
    if not get_team_item(team_id):
        raise ValueError("Team not found")

    catalog_by_key = {entry.alert_key: entry for entry in list_grafana_alert_catalog_items()}
    owned_alerts = []
    missing_alerts = []
    for ownership in list_alert_ownerships_for_team(team_id):
        entry = catalog_by_key.get(ownership.alert_key)
        if not entry:
            continue
        if entry.present_in_grafana:
            owned_alerts.append(entry)
        else:
            missing_alerts.append(entry)

    owned_alerts.sort(key=lambda item: (item.title.lower(), item.alert_key))
    missing_alerts.sort(key=lambda item: (item.title.lower(), item.alert_key))
    return TeamAlertOwnershipResponse(
        team_id=team_id,
        owned_alerts=owned_alerts,
        missing_alerts=missing_alerts,
    )


def claim_team_alert(
    team_id: str, alert_key: str, actor: AuthenticatedUser
) -> TeamAlertOwnershipResponse:
    if not get_team_item(team_id):
        raise ValueError("Team not found")
    owner_user_id = _require_team_owner(team_id, actor)

    entry = get_grafana_alert_catalog_item(alert_key)
    if not entry:
        raise ValueError("Alert not found")
    if not entry.present_in_grafana:
        raise ValueError("Only active Grafana alerts can be claimed")

    existing_owners = list_alert_ownerships_for_alert(alert_key)
    if existing_owners and all(item.team_id != team_id for item in existing_owners):
        raise ValueError("Alert is already owned by another team")
    if not existing_owners:
        timestamp = _now_iso()
        put_alert_ownership_item(
            AlertOwnership(
                alert_key=alert_key,
                team_id=team_id,
                created_by=owner_user_id,
                created_at=timestamp,
                updated_at=timestamp,
            )
        )

    return list_team_alerts(team_id, actor)


def unclaim_team_alert(
    team_id: str, alert_key: str, actor: AuthenticatedUser
) -> TeamAlertOwnershipResponse:
    if not get_team_item(team_id):
        raise ValueError("Team not found")
    _require_team_owner(team_id, actor)

    existing_owners = list_alert_ownerships_for_alert(alert_key)
    if not any(item.team_id == team_id for item in existing_owners):
        raise ValueError("Alert is not owned by this team")

    delete_alert_ownership_item(alert_key, team_id)
    return list_team_alerts(team_id, actor)
