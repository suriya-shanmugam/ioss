import math
from typing import Any

from models import (
    CrashLoopBackOffParameters,
    EndpointsNotReadyParameters,
    FaultParameters,
    HPAMaxReplicasReachedParameters,
    ImagePullBackOffParameters,
    OOMKilledParameters,
    PendingResourceExhaustionParameters,
    PVCFullParameters,
)
from orchestrator_types import FaultType, SimulationBaseline


def _parse_memory_to_bytes(value: Any) -> int:
    if isinstance(value, int):
        return value

    memory = str(value).strip()
    suffix_multipliers = {
        "Ki": 1024,
        "Mi": 1024 * 1024,
        "Gi": 1024 * 1024 * 1024,
    }

    for suffix, multiplier in suffix_multipliers.items():
        if memory.endswith(suffix):
            return int(memory[: -len(suffix)]) * multiplier

    return int(memory)


def _bytes_to_mib_ceil(value: int) -> int:
    return max(1, math.ceil(value / (1024 * 1024)))


def _build_busybox_allocator_command(memory_allocate: Any) -> list[str]:
    chunks = _bytes_to_mib_ceil(_parse_memory_to_bytes(memory_allocate))
    awk_program = (
        "BEGIN { "
        'chunk=sprintf("%1048576s"," "); '
        'gsub(/ /,"A",chunk); '
        f"for (i=0; i<{chunks}; i++) blocks[i]=chunk; "
        'while (1) system("/tools/busybox sleep 3600"); '
        "}"
    )
    return ["/tools/busybox", "awk", awk_program]


def _install_tools_init_container() -> dict:
    return {
        "name": "install-tools",
        "image": "busybox:1.36.1-musl",
        "command": ["/bin/sh", "-c", "cp /bin/busybox /tools/busybox && chmod +x /tools/busybox"],
        "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
    }


def _with_outage_tools(spec_patch: dict, target_container_name: str) -> dict:
    spec = spec_patch.setdefault("spec", {}).setdefault("template", {}).setdefault("spec", {})
    containers = spec.setdefault("containers", [])

    target_container = next(
        (container for container in containers if container.get("name") == target_container_name),
        None,
    )
    if target_container is None:
        raise ValueError(
            f"Outage-tools injection requires target container '{target_container_name}' to be present in the patch."
        )

    target_volume_mounts = target_container.setdefault("volumeMounts", [])
    if not any(
        mount.get("name") == "outage-tools" and mount.get("mountPath") == "/tools"
        for mount in target_volume_mounts
    ):
        target_volume_mounts.append({"name": "outage-tools", "mountPath": "/tools"})

    volumes = spec.setdefault("volumes", [])
    if not any(volume.get("name") == "outage-tools" for volume in volumes):
        volumes.append({"name": "outage-tools", "emptyDir": {}})

    init_containers = spec.setdefault("initContainers", [])
    if not any(container.get("name") == "install-tools" for container in init_containers):
        init_containers.append(_install_tools_init_container())

    return spec_patch


def _restore_original_template_spec(original_state: SimulationBaseline) -> dict:
    return {
        "spec": {
            "template": {
                "spec": {
                    "$patch": "replace",
                    **original_state.original_template_spec,
                }
            }
        }
    }


class FaultInjector:
    def get_injection_patch(self, target_container_name: str, parameters: FaultParameters) -> dict:
        """Returns the deployment patch necessary to inject the fault."""
        raise NotImplementedError

    def get_injection_manifest(
        self,
        name: str,
        namespace: str,
        container_name: str,
        image: str,
        parameters: FaultParameters,
    ) -> dict | None:
        """Returns a full SSA-ready manifest for injection, or None to fall back to SMP via get_injection_patch().

        Override this in injectors that need `command` or other fields to be owned as an SSA Apply
        operation so that a remediation agent can steal ownership via SSA force=True later.
        """
        return None

    def get_cleanup_patch(
        self, target_container_name: str, original_state: SimulationBaseline
    ) -> dict:
        """Returns the deployment patch necessary to revert the fault."""
        raise NotImplementedError

    async def pre_cleanup_action(
        self, k8s_manager, target_name: str, namespace: str, parameters: FaultParameters
    ):
        """Optional hook to run imperative actions before the cleanup patch is applied."""
        pass

    async def check_manifestation(
        self, k8s_manager, target_name: str, namespace: str, parameters: FaultParameters
    ) -> bool:
        """Optional hook to provide custom logic to determine if the fault has successfully manifested. Returns True if manifested."""
        return False

    async def check_resolution(
        self, k8s_manager, target_name: str, namespace: str, parameters: FaultParameters
    ) -> bool | None:
        """
        Optional hook to provide custom logic to determine if the fault has been resolved.
        Return True if resolved, False if not resolved, and None to fall back to the default (all replicas ready).
        """
        return None

    def get_stuck_replicaset_identifiers(self, parameters: FaultParameters) -> dict | None:
        """Returns the key-value pairs (like image or command) to identify replicasets stuck from this fault."""
        return None


class ImagePullBackOffInjector(FaultInjector):
    def get_injection_patch(
        self, target_container_name: str, parameters: ImagePullBackOffParameters
    ) -> dict:
        invalid_image = parameters.invalid_image
        return {
            "spec": {
                "template": {
                    "spec": {
                        "containers": [{"name": target_container_name, "image": invalid_image}]
                    }
                }
            }
        }

    def get_cleanup_patch(
        self, target_container_name: str, original_state: SimulationBaseline
    ) -> dict:
        return {
            "spec": {
                "template": {
                    "spec": {
                        "containers": [
                            {
                                "name": target_container_name,
                                "image": original_state.original_image,
                            }
                        ]
                    }
                }
            }
        }

    def get_stuck_replicaset_identifiers(
        self, parameters: ImagePullBackOffParameters
    ) -> dict | None:
        return {"image": parameters.invalid_image}


class CrashLoopBackOffInjector(FaultInjector):
    def get_injection_patch(
        self, target_container_name: str, parameters: CrashLoopBackOffParameters
    ) -> dict:
        crash_command = parameters.crash_command
        return _with_outage_tools(
            {
                "spec": {
                    "template": {
                        "spec": {
                            "containers": [
                                {"name": target_container_name, "command": crash_command}
                            ]
                        }
                    }
                }
            },
            target_container_name,
        )

    def get_cleanup_patch(
        self, target_container_name: str, original_state: SimulationBaseline
    ) -> dict:
        return _restore_original_template_spec(original_state)

    def get_stuck_replicaset_identifiers(
        self, parameters: CrashLoopBackOffParameters
    ) -> dict | None:
        return {"command": parameters.crash_command}


class PendingResourceExhaustionInjector(FaultInjector):
    def __init__(self):
        super().__init__()

    def get_injection_patch(
        self, target_container_name: str, parameters: PendingResourceExhaustionParameters
    ) -> dict:
        cpu = parameters.cpu
        memory = parameters.memory
        return {
            "spec": {
                "template": {
                    "spec": {
                        "containers": [
                            {
                                "name": target_container_name,
                                "resources": {
                                    "requests": {"cpu": str(cpu), "memory": str(memory)},
                                    "limits": {"cpu": str(cpu), "memory": str(memory)},
                                },
                            }
                        ]
                    }
                }
            }
        }

    def get_cleanup_patch(
        self, target_container_name: str, original_state: SimulationBaseline
    ) -> dict:
        return {
            "spec": {
                "template": {
                    "spec": {
                        "containers": [
                            {
                                "name": target_container_name,
                                "resources": original_state.original_resources,
                            }
                        ]
                    }
                }
            }
        }

    def get_stuck_replicaset_identifiers(
        self, parameters: PendingResourceExhaustionParameters
    ) -> dict | None:
        # We return None for this because the Kubernetes scheduler cleanly trims empty, unschedulable
        # replica sets during rollbacks without any manual intervention required from the orchestrator.
        return None


class OOMKilledInjector(FaultInjector):
    def __init__(self):
        super().__init__()

    def _resolve_oom_params(
        self, parameters: OOMKilledParameters
    ) -> tuple[str, list[str]]:
        memory_limit = parameters.memory_limit or parameters.memory or "32Mi"
        memory_allocate = parameters.memory_allocate
        if memory_allocate is None:
            memory_allocate = f"{_bytes_to_mib_ceil(_parse_memory_to_bytes(memory_limit)) + 16}Mi"
        oom_command = parameters.oom_command or _build_busybox_allocator_command(memory_allocate)
        return memory_limit, oom_command

    def get_injection_manifest(
        self,
        name: str,
        namespace: str,
        container_name: str,
        image: str,
        parameters: OOMKilledParameters,
    ) -> dict:
        """Full SSA manifest so `command` is owned as operation=Apply by outage-orchestrator.

        This is required because SSA force=True can only steal fields from other Apply
        managers. If we inject via SMP (operation=Update), the MCP agent's SSA force=True
        is silently blocked and the two-step ownership-transfer sequence in the runbook fails.
        """
        memory_limit, oom_command = self._resolve_oom_params(parameters)
        return {
            "apiVersion": "apps/v1",
            "kind": "Deployment",
            "metadata": {"name": name, "namespace": namespace},
            "spec": {
                "template": {
                    "spec": {
                        "initContainers": [_install_tools_init_container()],
                        "containers": [
                            {
                                "name": container_name,
                                "image": image,
                                "command": oom_command,
                                "resources": {
                                    "requests": {"memory": str(memory_limit)},
                                    "limits": {"memory": str(memory_limit)},
                                },
                                "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                            }
                        ],
                        "volumes": [{"name": "outage-tools", "emptyDir": {}}],
                    }
                }
            },
        }

    def get_injection_patch(
        self, target_container_name: str, parameters: OOMKilledParameters
    ) -> dict:
        memory_limit, oom_command = self._resolve_oom_params(parameters)
        return _with_outage_tools(
            {
                "spec": {
                    "template": {
                        "spec": {
                            "containers": [
                                {
                                    "name": target_container_name,
                                    "command": oom_command,
                                    "resources": {
                                        "requests": {"memory": str(memory_limit)},
                                        "limits": {"memory": str(memory_limit)},
                                    },
                                }
                            ]
                        }
                    }
                }
            },
            target_container_name,
        )

    def get_cleanup_patch(
        self, target_container_name: str, original_state: SimulationBaseline
    ) -> dict:
        return _restore_original_template_spec(original_state)

    def get_stuck_replicaset_identifiers(self, parameters: OOMKilledParameters) -> dict | None:
        return None


class PVCFullInjector(FaultInjector):
    def get_injection_patch(
        self, target_container_name: str, parameters: PVCFullParameters
    ) -> dict:
        volume_name = parameters.volume_name
        mount_path = parameters.mount_path

        if not volume_name or not mount_path:
            raise ValueError("PVCFull fault requires 'volume_name' and 'mount_path' parameters")

        return {
            "spec": {
                "template": {
                    "spec": {
                        "containers": [
                            # We append a sidecar container to fill the disk
                            {
                                "name": "pvc-filler",
                                "image": "busybox:latest",
                                "command": [
                                    "/bin/sh",
                                    "-c",
                                    f"dd if=/dev/zero of={mount_path}/.pvc-fill.dat bs=1M || true; sleep infinity",
                                ],
                                "volumeMounts": [{"name": volume_name, "mountPath": mount_path}],
                            }
                        ]
                    }
                }
            }
        }

    def get_cleanup_patch(
        self, target_container_name: str, original_state: SimulationBaseline
    ) -> dict:
        # To remove the sidecar, we must provide the patch to remove it.
        # In Kubernetes patch JSON (Strategic Merge Patch), we can remove an item from a list by prefixing the name with $patch: delete
        # However, the Python client's default patch merge can be tricky with lists.
        # The safest approach for strategic merge is to use $patch: delete on the specific container.
        return {
            "spec": {
                "template": {"spec": {"containers": [{"name": "pvc-filler", "$patch": "delete"}]}}
            }
        }

    async def pre_cleanup_action(
        self, k8s_manager, target_name: str, namespace: str, parameters: PVCFullParameters
    ):
        # Delete the file we created from the first available pod before removing the sidecar
        mount_path = parameters.mount_path
        if mount_path:
            # We execute rm inside the pvc-filler container because we know it has coreutils (busybox).
            # The target app container might be distroless and lacking 'rm'.
            await k8s_manager.exec_command_in_deployment(
                target_name, namespace, "pvc-filler", ["rm", "-f", f"{mount_path}/.pvc-fill.dat"]
            )

    def get_stuck_replicaset_identifiers(self, parameters: PVCFullParameters) -> dict | None:
        # ReplicaSets might get stuck trying to create the filler pod if the node is full,
        # but typically the scheduler handles trimming. However, if we modified the pod
        # template, we can identify stuck RS by the presence of the sidecar container image.
        return {"image": "busybox:latest"}

    async def check_manifestation(
        self, k8s_manager, target_name: str, namespace: str, parameters: PVCFullParameters
    ) -> bool:
        # PVCFull manifests not by crashing, but by the sidecar successfully running and filling the disk.
        # Once the pvc-filler container is Running, the dd command works to exhaust the PVC.
        try:
            pods = await k8s_manager.list_deployment_pods(target_name, namespace)
            for pod in pods.items:
                if pod.status.container_statuses:
                    for cs in pod.status.container_statuses:
                        if cs.name == "pvc-filler" and cs.state and cs.state.running:
                            return True
            return False
        except Exception:
            return False

    async def check_resolution(
        self, k8s_manager, target_name: str, namespace: str, parameters: PVCFullParameters
    ) -> bool | None:
        # PVCFull is resolved if the underlying volume capacity is no longer 100% full.
        # This gracefully supports an AI agent resolving the issue by expanding the PVC size!
        mount_path = parameters.mount_path
        if not mount_path:
            return False

        try:
            # We exec into pvc-filler because it's guaranteed to have sh and df.
            # If pvc-filler is gone, the agent might have deleted the sidecar as part of a fix,
            # but they still need to clear the file. If we can't exec, we return False (unresolved).
            cmd = ["sh", "-c", f"df -P {mount_path} | tail -1 | awk '{{print $5}}'"]
            returncode, stdout, stderr = await k8s_manager.exec_command_in_deployment(
                target_name, namespace, "pvc-filler", cmd
            )

            if returncode == 0:
                usage_str = stdout.strip().replace("%", "")
                if usage_str.isdigit():
                    return int(usage_str) < 100
        except Exception:
            pass

        return False


class EndpointsNotReadyInjector(FaultInjector):
    def get_injection_patch(
        self, target_container_name: str, parameters: EndpointsNotReadyParameters
    ) -> dict:
        command = parameters.exec_command
        timeout_seconds = parameters.timeout_seconds

        if not command:
            raise ValueError("EndpointsNotReady fault requires an 'exec_command' parameter")

        return _with_outage_tools(
            {
                "spec": {
                    "template": {
                        "spec": {
                            "containers": [
                                {
                                    "name": target_container_name,
                                    "readinessProbe": {
                                        "httpGet": None,  # Remove standard probe if it exists
                                        "tcpSocket": None,  # Ensure we don't end up with multiple handlers
                                        "exec": {"command": command},
                                        "initialDelaySeconds": 10,
                                        "periodSeconds": 10,
                                        "timeoutSeconds": timeout_seconds,
                                    },
                                }
                            ]
                        }
                    }
                }
            },
            target_container_name,
        )

    def get_cleanup_patch(
        self, target_container_name: str, original_state: SimulationBaseline
    ) -> dict:
        return _restore_original_template_spec(original_state)

    def get_stuck_replicaset_identifiers(
        self, parameters: EndpointsNotReadyParameters
    ) -> dict | None:
        return None

    async def check_manifestation(
        self, k8s_manager, target_name: str, namespace: str, parameters: EndpointsNotReadyParameters
    ) -> bool:
        # It's manifested if the pod is Running but Ready is False
        try:
            pods = await k8s_manager.list_deployment_pods(target_name, namespace)
            for pod in pods.items:
                if pod.status and pod.status.phase == "Running":
                    # Check conditions to see if Ready is False
                    for condition in pod.status.conditions or []:
                        if condition.type == "Ready" and condition.status == "False":
                            return True
            return False
        except Exception:
            return False


class HPAMaxReplicasReachedInjector(FaultInjector):
    def get_injection_patch(
        self, target_container_name: str, parameters: HPAMaxReplicasReachedParameters
    ) -> dict:
        return {
            "spec": {
                "template": {
                    "spec": {
                        "containers": [
                            {
                                "name": "cpu-stress",
                                "image": "busybox:latest",
                                "command": ["/bin/sh", "-c", "while true; do true; done"],
                                "resources": {"requests": {"cpu": "10m"}},
                            }
                        ]
                    }
                }
            }
        }

    def get_cleanup_patch(
        self, target_container_name: str, original_state: SimulationBaseline
    ) -> dict:
        original_template_spec = original_state.original_template_spec
        return {
            "spec": {
                "template": {
                    "spec": {
                        "$patch": "replace",
                        **original_template_spec,
                    }
                }
            }
        }

    def get_stuck_replicaset_identifiers(
        self, parameters: HPAMaxReplicasReachedParameters
    ) -> dict | None:
        return {"name": "cpu-stress", "image": "busybox:latest"}

    async def check_manifestation(
        self,
        k8s_manager,
        target_name: str,
        namespace: str,
        parameters: HPAMaxReplicasReachedParameters,
    ) -> bool:
        try:
            hpa = await k8s_manager.v2_autoscaling.read_namespaced_horizontal_pod_autoscaler(
                name=target_name, namespace=namespace
            )
            if hpa.status and hpa.status.conditions:
                for condition in hpa.status.conditions:
                    if condition.type == "ScalingLimited" and condition.status == "True":
                        return True
            return False
        except Exception:
            return False

    async def check_resolution(
        self,
        k8s_manager,
        target_name: str,
        namespace: str,
        parameters: HPAMaxReplicasReachedParameters,
    ) -> bool | None:
        try:
            hpa = await k8s_manager.v2_autoscaling.read_namespaced_horizontal_pod_autoscaler(
                name=target_name, namespace=namespace
            )
            if hpa.spec.max_replicas and hpa.spec.max_replicas > 1:
                dep = await k8s_manager.get_deployment(target_name, namespace)
                available = dep.get("status", {}).get("availableReplicas", 0)
                if available and available > 1:
                    return True
            return False
        except Exception:
            return False


FAULTS = {
    FaultType.IMAGE_PULL_BACK_OFF: ImagePullBackOffInjector(),
    FaultType.CRASH_LOOP_BACK_OFF: CrashLoopBackOffInjector(),
    FaultType.PENDING_RESOURCE_EXHAUSTION: PendingResourceExhaustionInjector(),
    FaultType.OOM_KILLED: OOMKilledInjector(),
    FaultType.PVC_FULL: PVCFullInjector(),
    FaultType.ENDPOINTS_NOT_READY: EndpointsNotReadyInjector(),
    FaultType.HPA_MAX_REPLICAS_REACHED: HPAMaxReplicasReachedInjector(),
}
