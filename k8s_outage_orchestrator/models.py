from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, SerializeAsAny, model_validator

from orchestrator_types import FaultType, TargetKind


class OutageType(str, Enum):
    RESOLVABLE = "resolvable"
    MITIGATABLE = "mitigatable"


class Target(BaseModel):
    kind: TargetKind
    name: str
    namespace: str = "default"


class FaultParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    container_name: str | None = None


class ImagePullBackOffParameters(FaultParameters):
    invalid_image: str = "nginx:invalid"


class CrashLoopBackOffParameters(FaultParameters):
    crash_command: list[str] = Field(
        default_factory=lambda: [
            "/tools/busybox",
            "sh",
            "-c",
            "echo 'Crashing...'; sleep 2; exit 1",
        ]
    )


class PendingResourceExhaustionParameters(FaultParameters):
    cpu: str = "999"
    memory: str = "999Gi"


class OOMKilledParameters(FaultParameters):
    memory_limit: str | None = None
    memory: str | None = None
    memory_allocate: str | None = None
    oom_command: list[str] | None = None


class PVCFullParameters(FaultParameters):
    volume_name: str | None = None
    mount_path: str | None = None


class EndpointsNotReadyParameters(FaultParameters):
    exec_command: list[str] | None = None
    timeout_seconds: int = 1


class HPAMaxReplicasReachedParameters(FaultParameters):
    pass


FAULT_PARAMETER_MODEL_BY_TYPE = {
    FaultType.IMAGE_PULL_BACK_OFF: ImagePullBackOffParameters,
    FaultType.CRASH_LOOP_BACK_OFF: CrashLoopBackOffParameters,
    FaultType.PENDING_RESOURCE_EXHAUSTION: PendingResourceExhaustionParameters,
    FaultType.OOM_KILLED: OOMKilledParameters,
    FaultType.PVC_FULL: PVCFullParameters,
    FaultType.ENDPOINTS_NOT_READY: EndpointsNotReadyParameters,
    FaultType.HPA_MAX_REPLICAS_REACHED: HPAMaxReplicasReachedParameters,
}


class Fault(BaseModel):
    type: FaultType
    parameters: SerializeAsAny[FaultParameters] = Field(default_factory=FaultParameters)

    @model_validator(mode="before")
    @classmethod
    def parse_parameters_by_fault_type(cls, data):
        if not isinstance(data, dict):
            return data

        parsed = dict(data)
        fault_type = FaultType(parsed["type"])
        parameter_model = FAULT_PARAMETER_MODEL_BY_TYPE[fault_type]
        parsed["parameters"] = parameter_model.model_validate(parsed.get("parameters") or {})
        return parsed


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
