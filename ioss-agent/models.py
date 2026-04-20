"""
Flexible data models for alert handling.
Designed to accept any alert format and pass available information to agents.
"""

from datetime import UTC, datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


class FlexibleAlert(BaseModel):
    """
    Flexible alert model that accepts any data.
    No strict validation - just pass through whatever is available.
    """

    # Raw data - store everything
    raw_data: Dict[str, Any] = Field(default_factory=dict)

    # Commonly extracted fields (optional)
    alert_name: Optional[str] = None
    severity: Optional[str] = None
    status: Optional[str] = None

    # Labels and annotations as flexible dicts
    labels: Dict[str, Any] = Field(default_factory=dict)
    annotations: Dict[str, Any] = Field(default_factory=dict)

    # Timing
    starts_at: Optional[str] = None
    ends_at: Optional[str] = None

    model_config = ConfigDict(extra="allow")


class AnalysisContext(BaseModel):
    """
    Context passed to agents for analysis.
    Contains whatever information was extracted from the alert.
    """

    # Raw alert data - let agents see everything
    raw_alert: Dict[str, Any] = Field(default_factory=dict)

    # Extracted labels (best effort)
    extracted_labels: Dict[str, str] = Field(default_factory=dict)

    # Suggested queries (agents can ignore or modify these)
    suggested_logql: Optional[str] = None
    suggested_promql: List[str] = Field(default_factory=list)

    # Time range hints
    time_range_start: Optional[str] = None
    time_range_end: Optional[str] = None

    # Human readable summary for agent
    alert_summary: str = ""

    # When True, supervisor/Kubernetes agent may use mutating cluster tools (see remediation_namespace)
    remediate: bool = False
    remediation_namespace: Optional[str] = None

    model_config = ConfigDict(extra="allow")


class EvidenceItem(BaseModel):
    """Minimal evidence item extracted by a worker agent."""

    source: str
    detail: str


class ToolUseRecord(BaseModel):
    """Compact record of a worker tool call."""

    tool_name: str
    args: Dict[str, Any] = Field(default_factory=dict)


class WorkerReport(BaseModel):
    """Structured final output emitted by a worker agent."""

    summary: str
    evidence: List[EvidenceItem] = Field(default_factory=list)
    confidence: Literal["low", "medium", "high"]
    status: Literal["conclusive", "inconclusive", "blocked", "not_applicable"]


class WorkerReportEnvelope(BaseModel):
    """Validated worker report payload plus runtime validity metadata."""

    valid: bool
    report: Optional[WorkerReport] = None


class WorkerMemory(BaseModel):
    """Carry-forward memory for a worker across repeated supervisor visits."""

    summary: str = ""
    confidence: Optional[Literal["low", "medium", "high"]] = None
    evidence: List[EvidenceItem] = Field(default_factory=list)
    tools_used: List[ToolUseRecord] = Field(default_factory=list)


class AnalysisResult(BaseModel):
    """Result from agent analysis."""

    model_config = ConfigDict(extra="allow")

    status: str = "completed"
    summary: str = ""
    findings: Dict[str, Any] = Field(default_factory=dict)
    recommendations: List[str] = Field(default_factory=list)
    analyzed_at: str = Field(default_factory=_utc_now_iso)
