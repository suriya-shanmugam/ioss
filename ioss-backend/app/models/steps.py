from __future__ import annotations

from enum import StrEnum
from typing import Any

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
from pydantic import BaseModel, Field, field_validator, model_validator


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


class IncidentStep(BaseModel):
    step_id: str
    incident_id: str
    kind: IncidentStepKind = IncidentStepKind.ANALYSIS
    actor_type: IncidentStepActorType = IncidentStepActorType.AGENT
    state: IncidentStepState
    trace_context: dict[str, str] = Field(default_factory=dict)
    attempt: int | None = None
    max_attempts: int | None = None
    next_run_at: str | None = None
    input_payload: StepInputPayload | None = None
    payload: dict[str, Any] | None = None
    result_payload: StepResultPayload | None = None
    error_payload: AgentResultErrorPayload | None = None
    claimed_until: str | None = None
    dispatch_id: str | None = None
    created_at: str
    updated_at: str | None = None
    attempts: list[IncidentStepAttempt] = Field(default_factory=list)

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
    trace_context: dict[str, str] = Field(default_factory=dict)
    result_status: AgentResultStatus | None = None
    input_payload: StepInputPayload
    result_payload: StepResultPayload | None = None
    error_payload: AgentResultErrorPayload | None = None
    worker_id: str | None = None
    langfuse_trace_id: str | None = None
    langfuse_trace_url: str | None = None
    claimed_until: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    created_at: str
    updated_at: str | None = None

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
