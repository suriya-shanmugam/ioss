from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class GrafanaLabels(BaseModel):
    model_config = ConfigDict(extra="allow")

    alertname: str = "UnknownAlert"
    severity: str = "unknown"
    pod: Optional[str] = None
    container: Optional[str] = None
    namespace: Optional[str] = None
    cluster: Optional[str] = None
    app: Optional[str] = None
    team: Optional[str] = None


class GrafanaAnnotation(BaseModel):
    model_config = ConfigDict(extra="allow")

    summary: Optional[str] = None
    description: Optional[str] = None
    runbook: Optional[str] = None


class GrafanaAlert(BaseModel):
    status: str
    labels: GrafanaLabels
    annotations: GrafanaAnnotation
    startsAt: str
    fingerprint: Optional[str] = None
    generatorURL: Optional[str] = None


class GrafanaWebhook(BaseModel):
    receiver: str
    status: str
    alerts: list[GrafanaAlert] = Field(min_length=1)
    groupKey: Optional[str] = None
