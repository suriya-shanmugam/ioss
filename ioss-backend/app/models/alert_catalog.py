from pydantic import BaseModel, Field


class GrafanaAlertCatalogEntry(BaseModel):
    alert_key: str
    rule_uid: str = ""
    title: str
    alert_name: str
    folder_title: str = ""
    group_name: str = ""
    labels: dict[str, str] = Field(default_factory=dict)
    annotations: dict[str, str] = Field(default_factory=dict)
    grafana_url: str = ""
    present_in_grafana: bool = True
    last_synced_at: str | None = None
    missing_since: str | None = None


class GrafanaAlertCatalogResponse(BaseModel):
    items: list[GrafanaAlertCatalogEntry] = Field(default_factory=list)


class AlertOwnership(BaseModel):
    alert_key: str
    team_id: str
    created_by: str
    created_at: str | None = None
    updated_at: str | None = None


class TeamAlertOwnershipResponse(BaseModel):
    team_id: str
    owned_alerts: list[GrafanaAlertCatalogEntry] = Field(default_factory=list)
    missing_alerts: list[GrafanaAlertCatalogEntry] = Field(default_factory=list)


class AlertCatalogSyncResponse(BaseModel):
    synced_at: str
    active_alert_count: int
    missing_alert_count: int
    total_catalog_count: int
