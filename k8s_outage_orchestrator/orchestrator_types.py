from enum import Enum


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
