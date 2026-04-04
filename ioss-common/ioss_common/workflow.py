from enum import StrEnum
from typing import Any, Dict, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class IncidentStatus(StrEnum):
    NEW = "new"
    ANALYZING = "analyzing"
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


class AgentWorkMessage(BaseModel):
    incident_id: str
    step_id: str
    status: IncidentStatus
    attempt: int
    dispatch_id: str
    input_payload: Dict[str, Any] = Field(default_factory=dict)


class AgentResultErrorPayload(BaseModel):
    message: str
    retryable: bool = False


class ExecutionRequestPayload(BaseModel):
    action_type: str
    params: Dict[str, Any] = Field(default_factory=dict)


class AnalyzeResultPayload(BaseModel):
    model_config = ConfigDict(use_enum_values=False)

    summary: str = ""
    decision: AnalyzeDecision
    execution_payload: Optional[ExecutionRequestPayload] = None
    data: Optional[Dict[str, Any]] = None

    @model_validator(mode="after")
    def validate_execution_payload(self):
        if self.decision is AnalyzeDecision.EXECUTE and self.execution_payload is None:
            raise ValueError("execution_payload is required when analyze decision is execute")
        return self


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
    dispatch_id: str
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
