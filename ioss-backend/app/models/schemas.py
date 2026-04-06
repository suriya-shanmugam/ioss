from enum import StrEnum
from typing import Any, Dict, List, Optional

from ioss_common.workflow import (
    AgentResultErrorPayload,
    AgentResultStatus,
    AnalyzeResultPayload,
    ExecuteResultPayload,
    IncidentStatus,
    StepInputPayload,
    StepResultPayload,
    VerifyResultPayload,
    validate_step_input_payload,
)
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# --- EXISTING GRAFANA MODELS ---
class IncidentStepState(StrEnum):
    PENDING = "pending"
    QUEUED = "queued"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    RETRY_SCHEDULED = "retry_scheduled"
    LEASE_EXPIRED = "lease_expired"
    FAILED = "failed"
    CANCELLED = "cancelled"


class IncidentStepKind(StrEnum):
    ANALYSIS = "analysis"
    REMEDIATION_PLAN = "remediation_plan"
    APPROVAL = "approval"
    EXECUTION = "execution"
    VERIFICATION = "verification"
    ESCALATION = "escalation"


class IncidentStepActorType(StrEnum):
    AGENT = "agent"
    HUMAN = "human"
    SYSTEM = "system"


RUNNABLE_INCIDENT_STEP_KINDS = {
    IncidentStepKind.ANALYSIS,
    IncidentStepKind.EXECUTION,
    IncidentStepKind.VERIFICATION,
}


class RemediationStatus(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    DISPATCHED = "dispatched"
    REJECTED = "rejected"
    FAILED = "failed"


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
    workflow_cycle_count: int = 1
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


class IncidentRemediation(BaseModel):
    plan_step_id: str
    status: RemediationStatus
    approved_at: Optional[str] = None
    approved_by: Optional[str] = None
    rejected_at: Optional[str] = None
    rejected_by: Optional[str] = None
    rejection_reason: Optional[str] = None
    execution_step_id: Optional[str] = None
    failure_reason: Optional[str] = None


class IncidentStep(BaseModel):
    step_id: str
    incident_id: str
    kind: IncidentStepKind = IncidentStepKind.ANALYSIS
    actor_type: IncidentStepActorType = IncidentStepActorType.AGENT
    state: IncidentStepState
    attempt: Optional[int] = None
    max_attempts: Optional[int] = None
    next_run_at: Optional[str] = None
    input_payload: Optional[StepInputPayload] = None
    payload: Optional[Dict[str, Any]] = None
    result_payload: Optional[StepResultPayload] = None
    error_payload: Optional[AgentResultErrorPayload] = None
    claimed_until: Optional[str] = None
    dispatch_id: Optional[str] = None
    worker_message_id: Optional[str] = None
    created_at: str
    updated_at: Optional[str] = None
    attempts: List["IncidentStepAttempt"] = Field(default_factory=list)

    @field_validator("input_payload", mode="before")
    @classmethod
    def validate_input_payload(cls, value):
        if value is None:
            return None
        return validate_step_input_payload(value)

    @field_validator("result_payload", mode="before")
    @classmethod
    def validate_result_payload(cls, value):
        if value is None or isinstance(
            value,
            (AnalyzeResultPayload, ExecuteResultPayload, VerifyResultPayload),
        ):
            return value
        if not isinstance(value, dict):
            raise TypeError("result_payload must be a dict or typed workflow result payload")
        return value

    @field_validator("error_payload", mode="before")
    @classmethod
    def validate_error_payload(cls, value):
        if value is None or isinstance(value, AgentResultErrorPayload):
            return value
        return AgentResultErrorPayload.model_validate(value)

    @model_validator(mode="after")
    def validate_payload_types(self):
        if self.kind in RUNNABLE_INCIDENT_STEP_KINDS:
            if self.input_payload is None:
                raise ValueError("input_payload is required for runnable step kinds")
            if self.attempt is None or self.max_attempts is None:
                raise ValueError("attempt and max_attempts are required for runnable step kinds")
        elif self.payload is None and self.result_payload is None:
            raise ValueError("payload or result_payload is required for non-runnable step kinds")
        if isinstance(self.result_payload, dict) and self.input_payload is not None:
            if self.input_payload.status == IncidentStatus.ANALYZING.value:
                self.result_payload = AnalyzeResultPayload.model_validate(self.result_payload)
            elif self.input_payload.status == IncidentStatus.EXECUTING.value:
                self.result_payload = ExecuteResultPayload.model_validate(self.result_payload)
            elif self.input_payload.status == IncidentStatus.VERIFYING.value:
                self.result_payload = VerifyResultPayload.model_validate(self.result_payload)
        return self


class IncidentStepAttempt(BaseModel):
    step_id: str
    attempt: int
    incident_id: str
    dispatch_id: str
    workflow_status: IncidentStatus
    step_state: IncidentStepState
    result_status: Optional[AgentResultStatus] = None
    input_payload: StepInputPayload
    result_payload: Optional[StepResultPayload] = None
    error_payload: Optional[AgentResultErrorPayload] = None
    worker_id: Optional[str] = None
    worker_message_id: Optional[str] = None
    claimed_until: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    created_at: str
    updated_at: Optional[str] = None

    @field_validator("input_payload", mode="before")
    @classmethod
    def validate_attempt_input_payload(cls, value):
        return validate_step_input_payload(value)

    @field_validator("result_payload", mode="before")
    @classmethod
    def validate_attempt_result_payload(cls, value):
        if value is None or isinstance(
            value,
            (AnalyzeResultPayload, ExecuteResultPayload, VerifyResultPayload),
        ):
            return value
        if not isinstance(value, dict):
            raise TypeError("result_payload must be a dict or typed workflow result payload")
        return value

    @field_validator("error_payload", mode="before")
    @classmethod
    def validate_attempt_error_payload(cls, value):
        if value is None or isinstance(value, AgentResultErrorPayload):
            return value
        return AgentResultErrorPayload.model_validate(value)

    @model_validator(mode="after")
    def validate_attempt_payload_types(self):
        if isinstance(self.result_payload, dict):
            if self.input_payload.status == IncidentStatus.ANALYZING.value:
                self.result_payload = AnalyzeResultPayload.model_validate(self.result_payload)
            elif self.input_payload.status == IncidentStatus.EXECUTING.value:
                self.result_payload = ExecuteResultPayload.model_validate(self.result_payload)
            elif self.input_payload.status == IncidentStatus.VERIFYING.value:
                self.result_payload = VerifyResultPayload.model_validate(self.result_payload)
        return self


class IncidentDetail(BaseModel):
    incident_id: str
    created_at: str
    updated_at: Optional[str] = None
    status: IncidentStatus
    alert_name: str
    severity: str
    grafana_metadata: Dict[str, Any]
    workflow_cycle_count: int = 1
    last_step_summary: Optional[str] = None
    last_error: Optional[str] = None

    # The heavy fields specific to details
    insights: List[InsightItem] = Field(default_factory=list)
    actions: List[ActionItem] = Field(default_factory=list)
    resolution_summary: Optional[str] = ""
    remediation: Optional[IncidentRemediation] = None
    steps: List[IncidentStep] = Field(default_factory=list)


class RemediationDecisionRequest(BaseModel):
    plan_step_id: str


class RejectRemediationRequest(RemediationDecisionRequest):
    reason: str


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
