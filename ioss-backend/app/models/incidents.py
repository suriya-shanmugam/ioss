from enum import StrEnum
from typing import Any

from ioss_common.workflow import DiagnosisContextPayload, IncidentStatus
from pydantic import BaseModel, Field

from app.models.steps import IncidentStep


class RemediationStatus(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    DISPATCHED = "dispatched"
    REJECTED = "rejected"
    FAILED = "failed"


class IncidentSummary(BaseModel):
    incident_id: str
    created_at: str
    updated_at: str | None = None
    status: IncidentStatus
    alert_name: str
    severity: str
    trace_id: str = ""
    grafana_metadata: dict[str, Any]
    workflow_cycle_count: int = 1
    last_step_summary: str | None = None
    last_error: str | None = None


class IncidentListResponse(BaseModel):
    items: list[IncidentSummary]
    next_token: str | None = None


class InsightItem(BaseModel):
    type: str
    key: str | None = None
    value: str | None = None
    result: str | None = None
    description: str | None = None


class ActionItem(BaseModel):
    command: str | None = None
    explanation: str | None = None
    result: str | None = None
    timestamp: str | None = None


class AgentServiceResponse(BaseModel):
    insights: list[InsightItem] = Field(default_factory=list)
    actions: list[ActionItem] = Field(default_factory=list)
    resolution_summary: str = ""
    updated_at: str | None = None


class IncidentRemediation(BaseModel):
    plan_step_id: str
    status: RemediationStatus
    approved_at: str | None = None
    approved_by: str | None = None
    rejected_at: str | None = None
    rejected_by: str | None = None
    rejection_reason: str | None = None
    execution_step_id: str | None = None
    failure_reason: str | None = None


class IncidentWorkflowUpdate(BaseModel):
    updated_at: str
    status: IncidentStatus | None = None
    workflow_cycle_count: int | None = None
    last_step_summary: str | None = None
    resolution_summary: str | None = None
    last_error: str | None = None
    actions: list[ActionItem] | None = None
    remediation: IncidentRemediation | None = None


class IncidentDetail(BaseModel):
    incident_id: str
    created_at: str
    updated_at: str | None = None
    status: IncidentStatus
    alert_name: str
    severity: str
    trace_id: str = ""
    grafana_metadata: dict[str, Any]
    workflow_cycle_count: int = 1
    last_step_summary: str | None = None
    last_error: str | None = None
    insights: list[InsightItem] = Field(default_factory=list)
    actions: list[ActionItem] = Field(default_factory=list)
    resolution_summary: str | None = ""
    diagnosis_context: DiagnosisContextPayload | None = None
    remediation: IncidentRemediation | None = None
    steps: list[IncidentStep] = Field(default_factory=list)
    notification_email_recipients: list[str] = Field(default_factory=list)
    notification_slack_channels: list[str] = Field(default_factory=list)
