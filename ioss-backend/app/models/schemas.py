from enum import StrEnum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# --- EXISTING GRAFANA MODELS ---
class IncidentStatus(StrEnum):
    NEW = "new"
    ANALYZING = "analyzing"
    EXECUTING = "executing"
    VERIFYING = "verifying"
    RESOLVED = "resolved"
    ESCALATED = "escalated"
    FAILED = "failed"


class IncidentStepState(StrEnum):
    PENDING = "pending"
    QUEUED = "queued"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    RETRY_SCHEDULED = "retry_scheduled"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AgentDecision(StrEnum):
    EXECUTE = "execute"
    RESOLVE = "resolve"
    ESCALATE = "escalate"
    REANALYZE = "reanalyze"


class AnalyzeDecision(StrEnum):
    EXECUTE = "execute"
    RESOLVE = "resolve"
    ESCALATE = "escalate"


class ExecuteDecision(StrEnum):
    VERIFY = "verify"
    ESCALATE = "escalate"


class VerifyDecision(StrEnum):
    RESOLVE = "resolve"
    REANALYZE = "reanalyze"
    ESCALATE = "escalate"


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


class GrafanaWebhook(BaseModel):
    receiver: str
    status: str
    alerts: List[GrafanaAlert]
    groupKey: Optional[str] = None


# --- NEW RESPONSE MODELS ---


# 1. Lightweight Summary (Matches DB format, excludes heavy analysis fields)
class IncidentSummary(BaseModel):
    incident_id: str
    created_at: str
    updated_at: Optional[str] = None
    status: IncidentStatus
    alert_name: str
    severity: str
    grafana_metadata: Dict[str, Any]  # Included as per DB format request
    last_step_summary: Optional[str] = None
    last_error: Optional[str] = None


class IncidentListResponse(BaseModel):
    items: List[IncidentSummary]
    next_token: Optional[str] = None


# 2. Full Detail View (Complete DB Record)
class InsightItem(BaseModel):
    type: str
    key: Optional[str] = None
    value: Optional[str] = None
    result: Optional[str] = None  # Raw tool output from agent
    description: Optional[str] = None


class ActionItem(BaseModel):
    command: Optional[str] = None
    explanation: Optional[str] = None
    result: Optional[str] = None
    timestamp: Optional[str] = None


# 3. Agent Service Response Model
class AgentServiceResponse(BaseModel):
    insights: List[InsightItem] = Field(default_factory=list)
    actions: List[ActionItem] = Field(default_factory=list)
    resolution_summary: str = ""
    updated_at: Optional[str] = None


class IncidentDetail(BaseModel):
    incident_id: str
    created_at: str
    updated_at: Optional[str] = None
    status: IncidentStatus
    alert_name: str
    severity: str
    grafana_metadata: Dict[str, Any]
    last_step_summary: Optional[str] = None
    last_error: Optional[str] = None

    # The heavy fields specific to details
    insights: List[InsightItem] = Field(default_factory=list)
    actions: List[ActionItem] = Field(default_factory=list)
    resolution_summary: Optional[str] = ""


class IncidentStep(BaseModel):
    step_id: str
    incident_id: str
    state: IncidentStepState
    attempt: int
    max_attempts: int
    next_run_at: Optional[str] = None
    input_payload: Dict[str, Any] = Field(default_factory=dict)
    result_payload: Optional[Dict[str, Any]] = None
    error_payload: Optional[Dict[str, Any]] = None
    claimed_until: Optional[str] = None
    worker_message_id: Optional[str] = None
    created_at: str
    updated_at: Optional[str] = None


class AgentWorkMessage(BaseModel):
    incident_id: str
    step_id: str
    status: IncidentStatus
    attempt: int


class AgentResultErrorPayload(BaseModel):
    message: str
    retryable: bool = False


class ExecutionRequestPayload(BaseModel):
    action_type: str
    params: Dict[str, Any] = Field(default_factory=dict)


class AnalyzeResultPayload(BaseModel):
    summary: str = ""
    decision: AnalyzeDecision
    execution_payload: Optional[ExecutionRequestPayload] = None
    data: Optional[Dict[str, Any]] = None


class ExecuteResultPayload(BaseModel):
    summary: str = ""
    decision: ExecuteDecision
    data: Optional[Dict[str, Any]] = None


class VerifyResultPayload(BaseModel):
    summary: str = ""
    decision: VerifyDecision
    data: Optional[Dict[str, Any]] = None


class BaseAgentResultMessage(BaseModel):
    incident_id: str
    step_id: str
    status: IncidentStatus
    attempt: int
    result_status: str
    worker_id: Optional[str] = None
    error_payload: Optional[AgentResultErrorPayload] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None


class AnalyzeAgentResultMessage(BaseAgentResultMessage):
    status: IncidentStatus = IncidentStatus.ANALYZING
    result_payload: Optional[AnalyzeResultPayload] = None


class ExecuteAgentResultMessage(BaseAgentResultMessage):
    status: IncidentStatus = IncidentStatus.EXECUTING
    result_payload: Optional[ExecuteResultPayload] = None


class VerifyAgentResultMessage(BaseAgentResultMessage):
    status: IncidentStatus = IncidentStatus.VERIFYING
    result_payload: Optional[VerifyResultPayload] = None


class UserProfile(BaseModel):
    user_id: str
    email: str = ""
    display_name: str = ""
    phone_number: Optional[str] = None
    sms_opt_in: bool = False
    email_opt_in: bool = False
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class UpdateUserProfileRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    email: Optional[str] = None
    display_name: Optional[str] = None
    phone_number: Optional[str] = None
    sms_opt_in: bool = False
    email_opt_in: bool = False

    @field_validator("phone_number")
    @classmethod
    def validate_phone_number(cls, value: Optional[str]) -> Optional[str]:
        if value in (None, ""):
            return None

        normalized = "".join(char for char in value if char.isdigit() or char == "+")
        if normalized.startswith("00"):
            normalized = f"+{normalized[2:]}"
        if not normalized.startswith("+"):
            normalized = f"+{normalized}"

        digits_only = normalized[1:]
        if not digits_only.isdigit() or not 8 <= len(digits_only) <= 15:
            raise ValueError("phone_number must be a valid international number")

        return normalized

    @model_validator(mode="after")
    def validate_sms_settings(self):
        if self.sms_opt_in and not self.phone_number:
            raise ValueError("phone_number is required when sms_opt_in is enabled")
        return self
