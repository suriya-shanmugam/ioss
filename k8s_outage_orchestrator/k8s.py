import asyncio
import logging
from kubernetes_asyncio import client, config, watch
from kubernetes_asyncio.client.rest import ApiException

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
            await config.load_kube_config()
            self._api_client = client.ApiClient()
            self.v1_apps = client.AppsV1Api(self._api_client)
            self.v1_core = client.CoreV1Api(self._api_client)
            self.v2_autoscaling = client.AutoscalingV2Api(self._api_client)
            logger.info("K8s asyncio client initialized.")
        except Exception as e:
            logger.error(f"Failed to load kubeconfig: {e}")
            raise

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
            await self.v1_apps.patch_namespaced_deployment(name, namespace, body=patch)
            logger.info(f"Patched deployment {name} in {namespace}")
        except ApiException as e:
            logger.error(f"Error patching deployment {name}: {e}")
            raise

    async def wait_for_deployment_ready(self, name: str, namespace: str, expected_replicas: int, cancel_event: asyncio.Event):
        """
        Watch the deployment until its available replicas match expected replicas.
        Used by the Verifier.
        """
        w = watch.Watch()
        try:
            # We use an async generator to watch events
            async for event in w.stream(self.v1_apps.list_namespaced_deployment, namespace=namespace):
                if cancel_event.is_set():
                    logger.info(f"Watch for {name} cancelled.")
                    w.stop()
                    return False
                    
                obj = event['object']
                if obj.metadata.name == name:
                    status = obj.status
                    available = status.available_replicas or 0
                    updated = status.updated_replicas or 0
                    replicas = status.replicas or 0
                    observed_generation = status.observed_generation or 0
                    generation = obj.metadata.generation or 0
                    
                    logger.info(f"Deployment {name} ready replicas: {available}/{expected_replicas}, updated: {updated}, replicas: {replicas}")
                    
                    # Deployment is fully rolled out when:
                    # - The controller has observed the latest generation
                    # - All replicas are the updated version
                    # - There are no old replicas lying around (replicas == updated)
                    # - The required number of replicas are available
                    if (observed_generation >= generation and 
                        updated == expected_replicas and 
                        replicas == expected_replicas and 
                        available == expected_replicas):
                        logger.info(f"Deployment {name} fully recovered!")
                        w.stop()
                        return True
        except Exception as e:
            logger.error(f"Watch error: {e}")
            w.stop()
            raise
        return False

    async def wait_for_fault_manifestation(self, name: str, namespace: str, expected_replicas: int, cancel_event: asyncio.Event):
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
            rs_list = await self.v1_apps.list_namespaced_replica_set(namespace=namespace, label_selector=label_selector)
            return self.api_client().sanitize_for_serialization(rs_list)
        except ApiException as e:
            logger.error(f"Error listing replicasets in {namespace}: {e}")
            raise

    async def get_failing_pod_status(self, name: str, namespace: str) -> str | None:
        """Fetch the pods for a deployment and return a formatted string if a pod is definitively failing."""
        try:
            failed_reasons = {"CrashLoopBackOff", "ImagePullBackOff", "ErrImagePull", "RunContainerError", "Error", "CreateContainerConfigError", "OOMKilled"}
            # Assumes pods have a label matching the deployment name (app=name)
            pods = await self.v1_core.list_namespaced_pod(namespace=namespace, label_selector=f"app={name}")
            for pod in pods.items:
                # Ignore pods that are gracefully terminating
                if pod.metadata.deletion_timestamp is not None:
                    continue
                    
                if pod.status.phase == "Pending" and pod.status.conditions:
                    for cond in pod.status.conditions:
                        if cond.type == "PodScheduled" and cond.status == "False" and cond.reason == "Unschedulable":
                            return f"Pod {pod.metadata.name} is Unschedulable: {cond.message}"
                            
                if pod.status.container_statuses:
                    for cs in pod.status.container_statuses:
                        if not cs.ready and cs.state.waiting and cs.state.waiting.reason in failed_reasons:
                            reason = cs.state.waiting.reason
                            message = cs.state.waiting.message or ""
                            return f"Pod {pod.metadata.name} container '{cs.name}' is in {reason}. {message}"
                        elif not cs.ready and cs.state.terminated and cs.state.terminated.reason in ["Error", "OOMKilled"]:
                            reason = cs.state.terminated.reason
                            exit_code = cs.state.terminated.exit_code
                            return f"Pod {pod.metadata.name} container '{cs.name}' terminated ({reason}) with exit code {exit_code}."
                    
                        # If the Memory Limit is astronomically low (like 1Mi), the containerd shim itself crashes 
                        # trying to initialize the namespace and leaves the Pod eternally in ContainerCreating.
                        elif not cs.ready and cs.state.waiting and cs.state.waiting.reason == "ContainerCreating":
                            events = await self.v1_core.list_namespaced_event(
                                namespace=namespace, 
                                field_selector=f"involvedObject.name={pod.metadata.name},involvedObject.kind=Pod"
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
            body = client.V1DeleteOptions(propagation_policy='Background')
            await self.v1_apps.delete_namespaced_replica_set(name=name, namespace=namespace, body=body)
            logger.info(f"Deleted replicaset {name} in {namespace}")
        except ApiException as e:
            logger.error(f"Error deleting replicaset {name} in {namespace}: {e}")
            raise

    async def exec_command_in_deployment(self, name: str, namespace: str, container: str, command: list[str]) -> tuple[int, str, str]:
        """
        Execute a command in the first available pod of a deployment.
        Returns a tuple of (returncode, stdout, stderr).
        """
        try:
            # First, get the pods for this deployment
            pods = await self.v1_core.list_namespaced_pod(namespace=namespace, label_selector=f"app={name}")
            if not pods.items:
                raise Exception(f"No pods found for deployment {name}")
                
            # Grab the first pod
            pod_name = pods.items[0].metadata.name
            
            # Construct the kubectl exec command
            cmd = ["kubectl", "exec", pod_name, "-c", container, "-n", namespace, "--"] + command
            
            logger.info(f"Executing command in {pod_name}_{container}: {' '.join(cmd)}")
            
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            stdout, stderr = await process.communicate()
            
            return process.returncode, stdout.decode().strip(), stderr.decode().strip()
            
        except Exception as e:
            logger.error(f"Error executing command in deployment {name}: {e}")
            raise
