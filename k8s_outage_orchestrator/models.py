from enum import Enum
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field

from orchestrator_types import FaultType, TargetKind


class OutageType(str, Enum):
    RESOLVABLE = "resolvable"
    MITIGATABLE = "mitigatable"


class Target(BaseModel):
    kind: TargetKind
    name: str
    namespace: str = "default"


class Fault(BaseModel):
    type: FaultType
    parameters: Dict[str, Any] = Field(default_factory=dict)


class ScenarioDef(BaseModel):
    schema_version: str = "v1alpha1"
    name: str
    description: Optional[str] = None
    outage_type: OutageType
    sla_seconds: int
    stability_seconds: int = 20
    target: Target
    fault: Fault


class SimulationStatus(str, Enum):
    PENDING = "PENDING"
    BASELINE_CHECK = "BASELINE_CHECK"
    INJECTING = "INJECTING"
    WAITING = "WAITING"
    MANIFESTED = "MANIFESTED"
    RESOLVED = "RESOLVED"
    VERIFIED = "VERIFIED"
    FAILED = "FAILED"
    CLEANING_UP = "CLEANING_UP"
    COMPLETED = "COMPLETED"


class SimulationResult(BaseModel):
    id: str
    scenario_name: str
    status: SimulationStatus
    message: str = ""
