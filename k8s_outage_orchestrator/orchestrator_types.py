from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class TargetKind(str, Enum):
    DEPLOYMENT = "Deployment"


class FaultType(str, Enum):
    CRASH_LOOP_BACK_OFF = "CrashLoopBackOff"
    OOM_KILLED = "OOMKilled"
    IMAGE_PULL_BACK_OFF = "ImagePullBackOff"
    PENDING_RESOURCE_EXHAUSTION = "PendingResourceExhaustion"
    ENDPOINTS_NOT_READY = "EndpointsNotReady"
    PVC_FULL = "PVCFull"
    HPA_MAX_REPLICAS_REACHED = "HPAMaxReplicasReached"


class ReadinessProbeType(str, Enum):
    HTTP_GET = "httpGet"
    GRPC = "grpc"
    TCP_SOCKET = "tcpSocket"
    EXEC = "exec"


@dataclass(frozen=True)
class PvcMount:
    volume_name: str
    mount_path: str
    claim_name: str


@dataclass
class DeploymentCapabilities:
    container_names: list[str]
    service_names: list[str] = field(default_factory=list)
    hpa_names: list[str] = field(default_factory=list)
    pvc_mounts_by_container: dict[str, list[PvcMount]] = field(default_factory=dict)
    readiness_probe_type_by_container: dict[str, ReadinessProbeType | None] = field(
        default_factory=dict
    )
    has_outage_tools: bool = False
    target_container_name: str | None = None
    target_container_found: bool = False

    @property
    def target_container_pvc_mounts(self) -> list[PvcMount]:
        if not self.target_container_name:
            return []
        return self.pvc_mounts_by_container.get(self.target_container_name, [])

    @property
    def target_container_readiness_probe_type(self) -> ReadinessProbeType | None:
        if not self.target_container_name:
            return None
        return self.readiness_probe_type_by_container.get(self.target_container_name)


@dataclass
class SimulationBaseline:
    name: str
    namespace: str
    original_image: str | None
    original_command: list[str] | None
    original_resources: dict[str, Any] | None
    original_readiness_probe: dict[str, Any] | None
    original_template_spec: dict[str, Any]
    expected_replicas: int
    alert_matchers: "AlertMatcher"
    resolved_target_container_name: str | None


@dataclass
class AlertMatcher:
    namespace: str | None = None
    exact_labels: dict[str, str] = field(default_factory=dict)
    label_in: dict[str, list[str]] = field(default_factory=dict)
    pod_prefixes: list[str] = field(default_factory=list)


@dataclass
class ScenarioExecutionPlan:
    fault_type: FaultType
    target_name: str
    target_namespace: str
    target_container_name: str | None
    capabilities: DeploymentCapabilities
    parameters: Any
    alert_name: str
    alert_matchers: AlertMatcher
    baseline: SimulationBaseline
