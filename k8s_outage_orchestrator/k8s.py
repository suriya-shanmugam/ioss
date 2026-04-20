import asyncio
import logging

from kubernetes_asyncio import client, config
from kubernetes_asyncio.client.rest import ApiException

from orchestrator_types import DeploymentCapabilities, PvcMount, ReadinessProbeType

logger = logging.getLogger(__name__)


class K8sManager:
    def __init__(self):
        self._api_client = None
        self.v1_apps = None
        self.v1_core = None
        self.v2_autoscaling = None

    async def initialize(self):
        """Initialize the async K8s client. Uses local kubeconfig."""
        try:
            await self.refresh()
            logger.info("K8s asyncio client initialized.")
        except Exception as e:
            logger.error(f"Failed to load kubeconfig: {e}")
            raise

    async def refresh(self):
        """Reload kubeconfig and rebuild API clients to pick up fresh auth."""
        await self.shutdown()
        await config.load_kube_config()
        self._api_client = client.ApiClient()
        self.v1_apps = client.AppsV1Api(self._api_client)
        self.v1_core = client.CoreV1Api(self._api_client)
        self.v2_autoscaling = client.AutoscalingV2Api(self._api_client)

    async def shutdown(self):
        """Close the shared Kubernetes API client cleanly."""
        if self._api_client is not None:
            await self._api_client.close()
            self._api_client = None

    async def get_deployment(self, name: str, namespace: str = "default") -> dict:
        """Fetch a deployment and return its dictionary representation."""
        try:
            dep = await self.v1_apps.read_namespaced_deployment(name, namespace)
            return self.api_client().sanitize_for_serialization(dep)
        except ApiException as e:
            logger.error(f"Error fetching deployment {name}: {e}")
            raise

    async def patch_deployment(self, name: str, namespace: str, patch: dict):
        """Patch a deployment."""
        try:
            await self.v1_apps.patch_namespaced_deployment(
                name,
                namespace,
                body=patch,
                _content_type="application/strategic-merge-patch+json",
                field_manager="outage-orchestrator",
            )
            logger.info(f"Patched deployment {name} in {namespace}")
        except ApiException as e:
            logger.error(f"Error patching deployment {name}: {e}")
            raise

    async def apply_deployment(self, name: str, namespace: str, manifest: dict):
        """Server-Side Apply a full deployment manifest with force=True.

        Using SSA (operation: Apply) ensures field ownership is recorded under
        'outage-orchestrator' as an Apply manager, which can later be stolen by
        another SSA client via force=True. Fields injected via SMP (operation: Update)
        cannot be evicted by SSA force=True, which is why this method exists.
        """
        try:
            await self.v1_apps.patch_namespaced_deployment(
                name,
                namespace,
                body=manifest,
                _content_type="application/apply-patch+yaml",
                field_manager="outage-orchestrator",
                force=True,
            )
            logger.info(f"SSA applied deployment {name} in {namespace}")
        except ApiException as e:
            logger.error(f"Error SSA applying deployment {name}: {e}")
            raise

    async def wait_for_deployment_ready(
        self, name: str, namespace: str, expected_replicas: int, cancel_event: asyncio.Event
    ):
        """
        Poll the deployment until its available replicas match expected replicas.
        Polling is simpler here and avoids leaking watch-related client sessions.
        """
        while not cancel_event.is_set():
            dep = await self.v1_apps.read_namespaced_deployment(name, namespace)
            status = dep.status
            available = status.available_replicas or 0
            updated = status.updated_replicas or 0
            replicas = status.replicas or 0
            observed_generation = status.observed_generation or 0
            generation = dep.metadata.generation or 0

            logger.info(
                f"Deployment {name} ready replicas: {available}/{expected_replicas}, updated: {updated}, replicas: {replicas}"
            )

            if (
                observed_generation >= generation
                and updated == expected_replicas
                and replicas == expected_replicas
                and available == expected_replicas
            ):
                logger.info(f"Deployment {name} fully recovered!")
                return True

            await asyncio.sleep(1)

        logger.info(f"Polling for {name} cancelled.")
        return False

    async def wait_for_fault_manifestation(
        self, name: str, namespace: str, expected_replicas: int, cancel_event: asyncio.Event
    ):
        """
        Poll pods until one definitively enters a failed state (CrashLoopBackOff, ImagePullBackOff, etc.).
        """
        logger.info(f"Polling pods for {name} to verify fault manifestation...")
        while not cancel_event.is_set():
            status = await self.get_failing_pod_status(name, namespace)
            if status:
                logger.info(f"Fault officially manifested on {name}: {status}")
                return True
            await asyncio.sleep(2)
        return False

    def api_client(self):
        if self._api_client is None:
            raise RuntimeError("K8s client is not initialized.")
        return self._api_client

    async def list_namespaced_replica_set(self, namespace: str, label_selector: str = "") -> dict:
        """List replicasets in a namespace, optionally filtered by a label selector."""
        try:
            rs_list = await self.v1_apps.list_namespaced_replica_set(
                namespace=namespace, label_selector=label_selector
            )
            return self.api_client().sanitize_for_serialization(rs_list)
        except ApiException as e:
            logger.error(f"Error listing replicasets in {namespace}: {e}")
            raise

    def deployment_label_selector(self, deployment: dict) -> str:
        """Convert a deployment's matchLabels selector into a Kubernetes label selector string."""
        match_labels = deployment.get("spec", {}).get("selector", {}).get("matchLabels", {})
        if not match_labels:
            raise RuntimeError(
                f"Deployment {deployment.get('metadata', {}).get('name')} has no spec.selector.matchLabels."
            )

        return ",".join(f"{key}={value}" for key, value in sorted(match_labels.items()))

    async def list_deployment_pods(self, name: str, namespace: str):
        """List pods that belong to a deployment by using the deployment's selector."""
        deployment = await self.get_deployment(name, namespace)
        label_selector = self.deployment_label_selector(deployment)
        return await self.v1_core.list_namespaced_pod(
            namespace=namespace, label_selector=label_selector
        )

    async def inspect_deployment_capabilities(
        self,
        name: str,
        namespace: str,
        target_container_name: str | None = None,
        deployment: dict | None = None,
    ) -> DeploymentCapabilities:
        """Inspect a deployment and the related namespace resources used by scenario preflight."""
        deployment = deployment or await self.get_deployment(name, namespace)
        pod_spec = deployment.get("spec", {}).get("template", {}).get("spec", {})
        template_labels = (
            deployment.get("spec", {}).get("template", {}).get("metadata", {}).get("labels", {})
        )
        containers = pod_spec.get("containers", [])
        init_containers = pod_spec.get("initContainers", [])
        volumes = pod_spec.get("volumes", [])

        if target_container_name:
            target_container = next(
                (c for c in containers if c.get("name") == target_container_name), None
            )
        else:
            target_container = containers[0] if len(containers) == 1 else None

        volume_by_name = {volume.get("name"): volume for volume in volumes}
        pvc_claims = {}
        readiness_probe_types = {}
        for container in containers:
            claims = []
            for mount in container.get("volumeMounts", []):
                volume = volume_by_name.get(mount.get("name"), {})
                claim_name = volume.get("persistentVolumeClaim", {}).get("claimName")
                if claim_name:
                    claims.append(
                        PvcMount(
                            volume_name=mount.get("name"),
                            mount_path=mount.get("mountPath"),
                            claim_name=claim_name,
                        )
                    )
            pvc_claims[container.get("name")] = claims
            readiness_probe = container.get("readinessProbe") or {}
            probe_type = None
            for handler_type in (
                ReadinessProbeType.HTTP_GET,
                ReadinessProbeType.GRPC,
                ReadinessProbeType.TCP_SOCKET,
                ReadinessProbeType.EXEC,
            ):
                if readiness_probe.get(handler_type.value) is not None:
                    probe_type = handler_type
                    break
            readiness_probe_types[container.get("name")] = probe_type

        services = await self.v1_core.list_namespaced_service(namespace=namespace)
        matching_services = []
        for service in services.items:
            selector = service.spec.selector or {}
            if selector and all(
                template_labels.get(key) == value for key, value in selector.items()
            ):
                matching_services.append(service.metadata.name)

        hpas = await self.v2_autoscaling.list_namespaced_horizontal_pod_autoscaler(
            namespace=namespace
        )
        matching_hpas = []
        for hpa in hpas.items:
            ref = hpa.spec.scale_target_ref
            if ref and ref.kind == "Deployment" and ref.name == name:
                matching_hpas.append(hpa.metadata.name)

        target_mounts = {
            mount.get("mountPath") for mount in (target_container or {}).get("volumeMounts", [])
        }
        install_tools_present = any(
            init.get("name") == "install-tools"
            and any(mount.get("mountPath") == "/tools" for mount in init.get("volumeMounts", []))
            for init in init_containers
        )
        outage_tools_volume_present = any(
            volume.get("name") == "outage-tools" for volume in volumes
        )

        return DeploymentCapabilities(
            container_names=[container.get("name") for container in containers],
            service_names=matching_services,
            hpa_names=matching_hpas,
            pvc_mounts_by_container=pvc_claims,
            readiness_probe_type_by_container=readiness_probe_types,
            has_outage_tools=install_tools_present
            and outage_tools_volume_present
            and "/tools" in target_mounts,
            target_container_name=target_container_name,
            target_container_found=target_container is not None,
        )

    async def get_failing_pod_status(self, name: str, namespace: str) -> str | None:
        """Fetch the pods for a deployment and return a formatted string if a pod is definitively failing."""
        try:
            failed_reasons = {
                "CrashLoopBackOff",
                "ImagePullBackOff",
                "ErrImagePull",
                "RunContainerError",
                "Error",
                "CreateContainerConfigError",
                "OOMKilled",
            }
            pods = await self.list_deployment_pods(name, namespace)
            for pod in pods.items:
                # Ignore pods that are gracefully terminating
                if pod.metadata.deletion_timestamp is not None:
                    continue

                if pod.status.phase == "Pending" and pod.status.conditions:
                    for cond in pod.status.conditions:
                        if (
                            cond.type == "PodScheduled"
                            and cond.status == "False"
                            and cond.reason == "Unschedulable"
                        ):
                            return f"Pod {pod.metadata.name} is Unschedulable: {cond.message}"

                if pod.status.container_statuses:
                    for cs in pod.status.container_statuses:
                        if (
                            not cs.ready
                            and cs.state.waiting
                            and cs.state.waiting.reason in failed_reasons
                        ):
                            reason = cs.state.waiting.reason
                            message = cs.state.waiting.message or ""
                            return f"Pod {pod.metadata.name} container '{cs.name}' is in {reason}. {message}"
                        elif (
                            not cs.ready
                            and cs.state.terminated
                            and cs.state.terminated.reason in ["Error", "OOMKilled"]
                        ):
                            reason = cs.state.terminated.reason
                            exit_code = cs.state.terminated.exit_code
                            return f"Pod {pod.metadata.name} container '{cs.name}' terminated ({reason}) with exit code {exit_code}."

                        # If the Memory Limit is astronomically low (like 1Mi), the containerd shim itself crashes
                        # trying to initialize the namespace and leaves the Pod eternally in ContainerCreating.
                        elif (
                            not cs.ready
                            and cs.state.waiting
                            and cs.state.waiting.reason == "ContainerCreating"
                        ):
                            events = await self.v1_core.list_namespaced_event(
                                namespace=namespace,
                                field_selector=f"involvedObject.name={pod.metadata.name},involvedObject.kind=Pod",
                            )
                            for event in events.items:
                                if "OOM-killed" in str(event.message):
                                    return f"Pod {pod.metadata.name} failed to create sandbox: {event.message}"
            return None
        except Exception as e:
            logger.error(f"Error fetching failing pod status: {e}")
            return None

    async def delete_namespaced_replica_set(self, name: str, namespace: str):
        """Delete a replicaset by name."""
        try:
            # Propagate deletion to dependent pods
            body = client.V1DeleteOptions(propagation_policy="Background")
            await self.v1_apps.delete_namespaced_replica_set(
                name=name, namespace=namespace, body=body
            )
            logger.info(f"Deleted replicaset {name} in {namespace}")
        except ApiException as e:
            logger.error(f"Error deleting replicaset {name} in {namespace}: {e}")
            raise

    async def exec_command_in_deployment(
        self, name: str, namespace: str, container: str, command: list[str]
    ) -> tuple[int, str, str]:
        """
        Execute a command in the first available pod of a deployment.
        Returns a tuple of (returncode, stdout, stderr).
        """
        try:
            pods = await self.list_deployment_pods(name, namespace)
            if not pods.items:
                raise Exception(f"No pods found for deployment {name}")

            # Grab the first pod
            pod_name = pods.items[0].metadata.name

            # Construct the kubectl exec command
            cmd = ["kubectl", "exec", pod_name, "-c", container, "-n", namespace, "--"] + command

            logger.info(f"Executing command in {pod_name}_{container}: {' '.join(cmd)}")

            process = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )

            stdout, stderr = await process.communicate()

            return process.returncode, stdout.decode().strip(), stderr.decode().strip()

        except Exception as e:
            logger.error(f"Error executing command in deployment {name}: {e}")
            raise
