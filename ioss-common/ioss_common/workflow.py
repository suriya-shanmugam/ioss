from enum import StrEnum
from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class IncidentStatus(StrEnum):
    NEW = "new"
    ANALYZING = "analyzing"
    PENDING_APPROVAL = "pending_approval"
    EXECUTING = "executing"
    VERIFYING = "verifying"
    RESOLVED = "resolved"
    ESCALATED = "escalated"
    FAILED = "failed"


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


class AgentResultStatus(StrEnum):
    COMPLETED = "completed"
    FAILED = "failed"


class AnalyzeStepInput(BaseModel):
    status: Literal["analyzing"]
    alert: Dict[str, Any]
    workflow_cycle_count: Optional[int] = None
    trigger_reason: Optional[str] = None


class AgentWorkMessage(BaseModel):
    incident_id: str
    step_id: str
    status: IncidentStatus
    attempt: int
    dispatch_id: str
    input_payload: "StepInputPayload"

    @field_validator("input_payload", mode="before")
    @classmethod
    def validate_input_payload(cls, value: Any) -> "StepInputPayload":
        return validate_step_input_payload(value)

    @model_validator(mode="after")
    def validate_input_matches_status(self):
        if self.input_payload.status != self.status.value:
            raise ValueError(
                f"input_payload.status must match status ({self.status.value}), got {self.input_payload.status}"
            )
        return self


class AgentResultErrorPayload(BaseModel):
    message: str
    retryable: bool = False


class ExecutionRequestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_type: str
    params: Dict[str, Any] = Field(default_factory=dict)


class DiagnosisEvidencePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Literal["logs", "metrics", "kubernetes", "alert", "runbook", "other"]
    summary: str


class DiagnosisScopePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cluster: str | None = None
    namespace: str
    service: str | None = None
    workload_kind: Literal[
        "Deployment", "StatefulSet", "DaemonSet", "Pod", "Job", "Unknown"
    ] = "Unknown"
    workload_name: str | None = None


class DiagnosisHypothesisPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str
    statement: str
    confidence: Literal["low", "medium", "high"]


class DiagnosisCandidateTargetsPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deployment_name: str | None = None
    pod_names: list[str] = Field(default_factory=list)
    node_names: list[str] = Field(default_factory=list)


class DiagnosisContextPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    incident_summary: str
    scope: DiagnosisScopePayload
    hypothesis: DiagnosisHypothesisPayload
    evidence: list[DiagnosisEvidencePayload] = Field(default_factory=list)
    candidate_targets: DiagnosisCandidateTargetsPayload


class AnalyzeResultPayload(BaseModel):
    model_config = ConfigDict(use_enum_values=False)

    summary: str = ""
    decision: AnalyzeDecision
    diagnosis_context: Optional[DiagnosisContextPayload] = None
    data: Optional[Dict[str, Any]] = None

    @model_validator(mode="after")
    def validate_diagnosis_context(self):
        if self.decision is AnalyzeDecision.EXECUTE and self.diagnosis_context is None:
            raise ValueError("diagnosis_context is required when analyze decision is execute")
        return self


class ExecuteResultPayload(BaseModel):
    summary: str = ""
    decision: ExecuteDecision
    data: Optional[Dict[str, Any]] = None


class VerifyResultPayload(BaseModel):
    summary: str = ""
    decision: VerifyDecision
    data: Optional[Dict[str, Any]] = None


class ExecuteStepInput(BaseModel):
    status: Literal["executing"]
    diagnosis_context: DiagnosisContextPayload
    workflow_cycle_count: Optional[int] = None


class VerifyStepInput(BaseModel):
    status: Literal["verifying"]
    execution: ExecuteResultPayload
    workflow_cycle_count: Optional[int] = None


StepInputPayload = AnalyzeStepInput | ExecuteStepInput | VerifyStepInput
StepResultPayload = AnalyzeResultPayload | ExecuteResultPayload | VerifyResultPayload


def validate_step_input_payload(value: Any) -> StepInputPayload:
    if isinstance(value, (AnalyzeStepInput, ExecuteStepInput, VerifyStepInput)):
        return value
    if not isinstance(value, dict):
        raise TypeError("step input payload must be a dict or typed step input model")

    status = value.get("status")
    if status == IncidentStatus.ANALYZING.value:
        return AnalyzeStepInput.model_validate(value)
    if status == IncidentStatus.EXECUTING.value:
        return ExecuteStepInput.model_validate(value)
    if status == IncidentStatus.VERIFYING.value:
        return VerifyStepInput.model_validate(value)
    raise ValueError(f"Unsupported step input status: {status}")


class BaseAgentResultMessage(BaseModel):
    incident_id: str
    step_id: str
    status: IncidentStatus
    attempt: int
    dispatch_id: str
    result_status: AgentResultStatus
    langfuse_trace_id: Optional[str] = None
    langfuse_trace_url: Optional[str] = None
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
