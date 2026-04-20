import asyncio
import json
import logging
import uuid
from contextlib import suppress
from typing import AsyncGenerator

from fastapi import Request

from errors import (
    AlertClearTimeoutError,
    AlertFireTimeoutError,
    BaselineStateError,
    CapabilityMismatchError,
    CleanupError,
    OrchestratorError,
    ScenarioValidationError,
    UnsupportedFaultError,
)
from faults import FAULTS
from grafana import GrafanaAlertMonitor
from k8s import K8sManager
from models import (
    EndpointsNotReadyParameters,
    FaultParameters,
    PVCFullParameters,
    ScenarioDef,
    SimulationStatus,
)
from orchestrator_types import (
    AlertMatcher,
    DeploymentCapabilities,
    FaultType,
    ReadinessProbeType,
    ScenarioExecutionPlan,
    SimulationBaseline,
    TargetKind,
)

logger = logging.getLogger(__name__)

ALERT_FIRE_TIMEOUT_SECONDS = 180
ALERT_CLEAR_TIMEOUT_SECONDS = 300
GENERIC_FAULT_TYPES = {
    FaultType.CRASH_LOOP_BACK_OFF,
    FaultType.OOM_KILLED,
    FaultType.IMAGE_PULL_BACK_OFF,
    FaultType.PENDING_RESOURCE_EXHAUSTION,
    FaultType.ENDPOINTS_NOT_READY,
}
SUPPORTED_GENERIC_DEPLOYMENTS = {
    "adservice",
    "cartservice",
    "checkoutservice",
    "currencyservice",
    "emailservice",
    "frontend",
    "paymentservice",
    "productcatalogservice",
    "recommendationservice",
    "shippingservice",
}


class ScenarioEngine:
    def __init__(self):
        self.is_running = False
        self.is_cleaning_up = False
        self.current_simulation_id = None
        self.current_scenario: ScenarioDef | None = None
        self.status = SimulationStatus.COMPLETED
        # A list to store events for SSE explicitly. In a production system this might be a proper pub/sub.
        self._event_queue: asyncio.Queue | None = None
        self.background_task: asyncio.Task | None = None

        # Kubernetes integration
        self.k8s = K8sManager()
        self.grafana = GrafanaAlertMonitor()
        self.execution_plan: ScenarioExecutionPlan | None = None
        self.baseline: SimulationBaseline | None = None

    async def initialize(self):
        await self.k8s.initialize()
        self.grafana.initialize()

    async def shutdown(self):
        if self.background_task and not self.background_task.done():
            self.background_task.cancel()
            with suppress(asyncio.CancelledError):
                await self.background_task
        await self.k8s.shutdown()

    async def _publish_event(self, status: SimulationStatus, message: str):
        """Publish a state change to the SSE queue and local log."""
        self.status = status
        event_data = {"status": status.value, "message": message}
        logger.info(f"SIMULATION_EVENT: {json.dumps(event_data)}")
        if self._event_queue:
            await self._event_queue.put(event_data)

    async def start_simulation(self, scenario: ScenarioDef) -> str:
        await self.k8s.refresh()
        self.is_running = True
        self.current_simulation_id = str(uuid.uuid4())
        self.current_scenario = scenario
        self._event_queue = asyncio.Queue()
        self.execution_plan = None
        self.baseline = None

        # Start the state machine in the background
        self.background_task = asyncio.create_task(self._run_state_machine())
        return self.current_simulation_id

    async def _state_pending(self) -> SimulationStatus:
        await self._publish_event(SimulationStatus.PENDING, "Starting simulation state machine...")
        return SimulationStatus.BASELINE_CHECK

    def _resolve_target_container_name(
        self, scen: ScenarioDef, capabilities: DeploymentCapabilities
    ) -> str | None:
        requested_container_name = scen.fault.parameters.container_name
        if requested_container_name:
            return requested_container_name

        container_names = capabilities.container_names
        if len(container_names) == 1:
            return container_names[0]

        return None

    def _resolve_fault_parameters(
        self, scen: ScenarioDef, capabilities: DeploymentCapabilities
    ) -> FaultParameters:
        parameters = scen.fault.parameters

        if (
            scen.fault.type == FaultType.ENDPOINTS_NOT_READY
            and isinstance(parameters, EndpointsNotReadyParameters)
            and parameters.exec_command is None
        ):
            return EndpointsNotReadyParameters.model_validate(
                {
                    **parameters.model_dump(),
                    "exec_command": ["/tools/busybox", "sh", "-c", "exit 1"],
                }
            )

        if (
            scen.fault.type == FaultType.PVC_FULL
            and isinstance(parameters, PVCFullParameters)
            and parameters.volume_name is None
        ):
            pvc_claims = capabilities.target_container_pvc_mounts
            if len(pvc_claims) == 1:
                return PVCFullParameters.model_validate(
                    {
                        **parameters.model_dump(),
                        "volume_name": pvc_claims[0].volume_name,
                        "mount_path": pvc_claims[0].mount_path,
                    }
                )

        return parameters

    def _validate_scenario_capabilities(
        self, scen: ScenarioDef, capabilities: DeploymentCapabilities
    ):
        if scen.target.kind != TargetKind.DEPLOYMENT:
            raise ScenarioValidationError(
                f"Unsupported target kind '{scen.target.kind}'. Only Deployment targets are currently supported."
            )

        fault_type = scen.fault.type
        target_name = scen.target.name
        target_container_name = capabilities.target_container_name

        if fault_type in GENERIC_FAULT_TYPES and target_name not in SUPPORTED_GENERIC_DEPLOYMENTS:
            raise CapabilityMismatchError(
                f"Fault '{fault_type}' is not supported for deployment '{target_name}' in Phase 5. "
                "Supported generic targets are standard app deployments and exclude loadgenerator and redis-cart."
            )

        if target_container_name and not capabilities.target_container_found:
            raise CapabilityMismatchError(
                f"Container '{target_container_name}' not found in deployment '{target_name}'"
            )

        if fault_type in GENERIC_FAULT_TYPES and not target_container_name:
            raise CapabilityMismatchError(
                f"Fault '{fault_type}' requires a target container, but deployment '{target_name}' does not have a "
                "single auto-resolvable container. Specify fault.parameters.container_name explicitly."
            )

        if fault_type == FaultType.ENDPOINTS_NOT_READY and not capabilities.service_names:
            raise CapabilityMismatchError(
                f"Fault '{fault_type}' is not supported for deployment '{target_name}' because no matching Service was found."
            )

        if fault_type == FaultType.ENDPOINTS_NOT_READY:
            probe_type = capabilities.target_container_readiness_probe_type
            if probe_type != ReadinessProbeType.HTTP_GET:
                raise CapabilityMismatchError(
                    f"Fault '{fault_type}' is only supported for HTTP readiness probes; deployment "
                    f"'{target_name}' uses {probe_type.value if probe_type else 'no readiness probe'}."
                )

        if fault_type == FaultType.PVC_FULL:
            if not isinstance(scen.fault.parameters, PVCFullParameters):
                raise ScenarioValidationError(
                    f"Fault '{fault_type}' parameters are not a PVCFullParameters model."
                )
            pvc_claims = capabilities.target_container_pvc_mounts
            requested_volume_name = scen.fault.parameters.volume_name
            if requested_volume_name:
                pvc_claims = [
                    claim for claim in pvc_claims if claim.volume_name == requested_volume_name
                ]
            elif len(pvc_claims) > 1:
                raise CapabilityMismatchError(
                    f"Fault '{fault_type}' is ambiguous for deployment '{target_name}' because target container "
                    f"'{target_container_name}' mounts multiple PVC-backed volumes. Specify fault.parameters.volume_name."
                )
            if not pvc_claims:
                raise CapabilityMismatchError(
                    f"Fault '{fault_type}' is not supported for deployment '{target_name}' because target container "
                    f"'{target_container_name}' does not mount the requested PVC volume."
                )

        if (
            fault_type == FaultType.HPA_MAX_REPLICAS_REACHED
            and target_name not in capabilities.hpa_names
        ):
            raise CapabilityMismatchError(
                f"Fault '{fault_type}' is not supported for deployment '{target_name}' because no HPA targets this deployment."
            )

    def _build_alert_matchers(
        self, scen: ScenarioDef, capabilities: DeploymentCapabilities
    ) -> AlertMatcher:
        target_name = scen.target.name
        target_namespace = scen.target.namespace
        target_container_name = (
            capabilities.target_container_name or scen.fault.parameters.container_name
        )
        fault_type = scen.fault.type

        matchers = AlertMatcher(namespace=target_namespace)

        if fault_type in {
            FaultType.CRASH_LOOP_BACK_OFF,
            FaultType.OOM_KILLED,
            FaultType.IMAGE_PULL_BACK_OFF,
        }:
            matchers.pod_prefixes.append(f"{target_name}-")
            if target_container_name:
                matchers.exact_labels["container"] = target_container_name
            return matchers

        if fault_type == FaultType.PENDING_RESOURCE_EXHAUSTION:
            matchers.pod_prefixes.append(f"{target_name}-")
            return matchers

        if fault_type == FaultType.ENDPOINTS_NOT_READY:
            service_names = capabilities.service_names
            if service_names:
                matchers.label_in["endpoint"] = service_names
            return matchers

        if fault_type == FaultType.PVC_FULL:
            pvc_claim_names = [
                claim.claim_name
                for claim in capabilities.target_container_pvc_mounts
                if claim.claim_name
            ]
            if pvc_claim_names:
                matchers.label_in["persistentvolumeclaim"] = pvc_claim_names
            return matchers

        if fault_type == FaultType.HPA_MAX_REPLICAS_REACHED:
            hpa_names = capabilities.hpa_names
            if hpa_names:
                matchers.label_in["horizontalpodautoscaler"] = hpa_names
            return matchers

        return matchers

    def _build_simulation_baseline(
        self,
        target_name: str,
        target_ns: str,
        baseline_dep: dict,
        resolved_container_name: str | None,
    ) -> SimulationBaseline:
        original_image = None
        original_command = None
        original_resources = None
        original_readiness_probe = None
        for container in (
            baseline_dep.get("spec", {}).get("template", {}).get("spec", {}).get("containers", [])
        ):
            if container.get("name") == resolved_container_name:
                original_image = container.get("image")
                original_command = container.get("command")
                original_resources = container.get("resources")
                original_readiness_probe = container.get("readinessProbe")
                break

        return SimulationBaseline(
            name=target_name,
            namespace=target_ns,
            original_image=original_image,
            original_command=original_command,
            original_resources=original_resources,
            original_readiness_probe=original_readiness_probe,
            original_template_spec=baseline_dep.get("spec", {}).get("template", {}).get("spec", {}),
            expected_replicas=baseline_dep.get("spec", {}).get("replicas", 1),
            alert_matchers=AlertMatcher(),
            resolved_target_container_name=resolved_container_name,
        )

    async def _prepare_execution_plan(
        self, scen: ScenarioDef, baseline_dep: dict
    ) -> ScenarioExecutionPlan:
        target_name = scen.target.name
        target_ns = scen.target.namespace
        alert_name = self.grafana.alert_name_for_fault(scen.fault.type)
        requested_container_name = scen.fault.parameters.container_name
        capabilities = await self.k8s.inspect_deployment_capabilities(
            target_name,
            target_ns,
            target_container_name=requested_container_name,
            deployment=baseline_dep,
        )
        resolved_container_name = self._resolve_target_container_name(scen, capabilities)
        capabilities.target_container_name = resolved_container_name
        capabilities.target_container_found = (
            resolved_container_name in capabilities.container_names
        )
        resolved_parameters = self._resolve_fault_parameters(scen, capabilities)
        scen.fault.parameters = resolved_parameters
        self._validate_scenario_capabilities(scen, capabilities)
        alert_matchers = self._build_alert_matchers(scen, capabilities)
        baseline = self._build_simulation_baseline(
            target_name, target_ns, baseline_dep, resolved_container_name
        )
        baseline.alert_matchers = alert_matchers

        return ScenarioExecutionPlan(
            fault_type=scen.fault.type,
            target_name=target_name,
            target_namespace=target_ns,
            target_container_name=resolved_container_name,
            capabilities=capabilities,
            parameters=resolved_parameters,
            alert_name=alert_name,
            alert_matchers=alert_matchers,
            baseline=baseline,
        )

    def _require_execution_plan(self) -> ScenarioExecutionPlan:
        if self.execution_plan is None:
            raise RuntimeError("Simulation execution plan is not initialized.")
        return self.execution_plan

    async def _state_baseline_check(self) -> SimulationStatus:
        scen = self.current_scenario
        target_name = scen.target.name
        target_ns = scen.target.namespace
        alert_name = self.grafana.alert_name_for_fault(scen.fault.type)

        await self._publish_event(
            SimulationStatus.BASELINE_CHECK,
            f"Checking baseline for {target_name} in {target_ns}...",
        )
        await self._publish_event(
            SimulationStatus.BASELINE_CHECK,
            f"Checking Grafana preflight state for alert {alert_name}...",
        )

        baseline_dep = await self.k8s.get_deployment(target_name, target_ns)
        plan = await self._prepare_execution_plan(scen, baseline_dep)

        if await self.grafana.is_alert_firing(alert_name, matchers=plan.alert_matchers):
            raise BaselineStateError(
                f"Grafana alert '{alert_name}' is already firing for target '{target_name}' before injection. "
                "Refusing to start from an unknown state."
            )

        self.execution_plan = plan
        self.baseline = plan.baseline
        return SimulationStatus.INJECTING

    async def _state_injecting(self) -> SimulationStatus:
        plan = self._require_execution_plan()

        await self._publish_event(
            SimulationStatus.INJECTING, f"Injecting fault type {plan.fault_type}..."
        )

        injector = FAULTS.get(plan.fault_type)
        if not injector:
            raise UnsupportedFaultError(f"Unsupported fault type {plan.fault_type}")

        await self._publish_event(
            SimulationStatus.INJECTING,
            f"Executing: Patching deployment {plan.target_name} via {plan.fault_type} injector",
        )

        manifest = injector.get_injection_manifest(
            plan.target_name,
            plan.target_namespace,
            plan.target_container_name,
            plan.baseline.original_image,
            plan.parameters,
        )
        if manifest is not None:
            await self.k8s.apply_deployment(plan.target_name, plan.target_namespace, manifest)
        else:
            patch = injector.get_injection_patch(plan.target_container_name, plan.parameters)
            if patch is None:
                raise ScenarioValidationError(
                    f"Failed to generate patch for fault {plan.fault_type}"
                )
            await self.k8s.patch_deployment(plan.target_name, plan.target_namespace, patch)

        return SimulationStatus.WAITING

    async def _state_waiting_manifestation(self, cancel_event: asyncio.Event) -> SimulationStatus:
        plan = self._require_execution_plan()
        injector = FAULTS.get(plan.fault_type)

        await self._publish_event(
            SimulationStatus.WAITING, f"Waiting for fault to manifest on {plan.target_name}..."
        )

        # We'll allow up to 2 minutes for the fault to actually bring things down
        async def manifestation_wait_loop():
            while not cancel_event.is_set():
                has_manifested = await injector.check_manifestation(
                    self.k8s, plan.target_name, plan.target_namespace, plan.parameters
                )
                if has_manifested:
                    return "Custom injector check passed"
                status = await self.k8s.get_failing_pod_status(
                    plan.target_name, plan.target_namespace
                )
                if status:
                    return status
                await asyncio.sleep(2)
            return None

        manifestation_task = asyncio.create_task(manifestation_wait_loop())
        try:
            evidence = await asyncio.wait_for(manifestation_task, timeout=120)
            if evidence:
                await self._publish_event(
                    SimulationStatus.WAITING, f"Evidence of fault: {evidence}"
                )
                await self._publish_event(
                    SimulationStatus.WAITING,
                    f"Waiting for Grafana alert {plan.alert_name} to fire...",
                )
                alert_fired = await self.grafana.wait_for_alert_state(
                    alert_name=plan.alert_name,
                    should_be_firing=True,
                    timeout_seconds=ALERT_FIRE_TIMEOUT_SECONDS,
                    poll_interval_seconds=5,
                    matchers=plan.alert_matchers,
                )
                if not alert_fired:
                    raise AlertFireTimeoutError(
                        f"Fault manifested in Kubernetes, but Grafana alert '{plan.alert_name}' did not fire within {ALERT_FIRE_TIMEOUT_SECONDS} seconds.",
                    )
                await self._publish_event(
                    SimulationStatus.MANIFESTED,
                    "Fault manifested successfully and Grafana alert is firing. Starting SLA timer.",
                )
                return SimulationStatus.MANIFESTED
            else:
                await self._publish_event(
                    SimulationStatus.FAILED, "Fault manifestation verification failed or cancelled."
                )
                return SimulationStatus.FAILED
        except asyncio.TimeoutError:
            await self._publish_event(
                SimulationStatus.FAILED,
                "Manifestation Timeout reached (2m). Fault never brought down target.",
            )
            return SimulationStatus.FAILED

    async def _state_waiting_resolution(self, cancel_event: asyncio.Event) -> SimulationStatus:
        scen = self.current_scenario
        plan = self._require_execution_plan()
        injector = FAULTS.get(plan.fault_type)
        timeout_seconds = scen.sla_seconds

        await self._publish_event(
            SimulationStatus.WAITING,
            f"Waiting for AI Agent resolution (SLA: {timeout_seconds}s)...",
        )

        start_time = asyncio.get_event_loop().time()
        deadline = start_time + timeout_seconds

        while asyncio.get_event_loop().time() < deadline:
            remaining_sla = deadline - asyncio.get_event_loop().time()
            if remaining_sla <= 0:
                break

            # Watch K8s events or use custom resolution check asynchronously until resolution or timeout happens
            async def wait_for_resolution():
                while not cancel_event.is_set():
                    # Try custom resolution first
                    is_resolved = await injector.check_resolution(
                        self.k8s, plan.target_name, plan.target_namespace, plan.parameters
                    )
                    if is_resolved is True:
                        return True
                    elif is_resolved is False:
                        # Explicitly not resolved, wait and check again
                        await asyncio.sleep(2)
                        continue

                    # Fallback to default ready check (is_resolved is None)
                    try:
                        local_cancel = asyncio.Event()
                        watch_task = asyncio.create_task(
                            self.k8s.wait_for_deployment_ready(
                                plan.target_name,
                                plan.target_namespace,
                                plan.baseline.expected_replicas,
                                local_cancel,
                            )
                        )
                        # Wait up to 5 seconds for readiness, then loop to check SLA
                        ready = await asyncio.wait_for(watch_task, timeout=5.0)
                        if ready:
                            return True
                    except asyncio.TimeoutError:
                        local_cancel.set()
                        watch_task.cancel()
                        with suppress(asyncio.CancelledError):
                            await watch_task
                        continue
                return False

            resolution_task = asyncio.create_task(wait_for_resolution())

            try:
                success = await asyncio.wait_for(resolution_task, timeout=remaining_sla)
            except asyncio.TimeoutError:
                break  # SLA breached

            if success:
                return SimulationStatus.RESOLVED

        await self._publish_event(
            SimulationStatus.FAILED,
            f"SLA Timeout reached ({timeout_seconds}s). Failed to resolve stably.",
        )
        return SimulationStatus.FAILED

    async def _state_verifying_stability(self) -> SimulationStatus:
        scen = self.current_scenario
        plan = self._require_execution_plan()
        stability_duration = getattr(scen, "stability_seconds", 20)

        await self._publish_event(
            SimulationStatus.RESOLVED,
            f"Deployment appears healthy. Verifying stability for {stability_duration}s...",
        )
        stability_start = asyncio.get_event_loop().time()

        while asyncio.get_event_loop().time() - stability_start < stability_duration:
            # 1. Check if a pod has explicitly failed
            failing_status = await self.k8s.get_failing_pod_status(
                plan.target_name, plan.target_namespace
            )
            if failing_status:
                await self._publish_event(
                    SimulationStatus.WAITING,
                    f"Instability detected: {failing_status}. Resuming SLA wait...",
                )
                return SimulationStatus.WAITING

            # 2. Check if deployment lost its 'Ready' status (e.g. paused rollout or unavailable replicas)
            dep = await self.k8s.get_deployment(plan.target_name, plan.target_namespace)
            status = dep.get("status", {})
            if not (
                status.get("observedGeneration", 0) >= dep.get("metadata", {}).get("generation", 0)
                and status.get("updatedReplicas", 0) == status.get("replicas", 0)
                and status.get("availableReplicas", 0) == status.get("replicas", 0)
            ):
                await self._publish_event(
                    SimulationStatus.WAITING,
                    "Deployment became unavailable during verification. Resuming SLA wait...",
                )
                return SimulationStatus.WAITING

            await asyncio.sleep(2)

        await self._publish_event(
            SimulationStatus.VERIFIED,
            "AI Agent successfully resolved the issue within SLA and maintained stability!",
        )
        return SimulationStatus.VERIFIED

    async def _state_cleanup(self, previous_state: SimulationStatus) -> SimulationStatus:
        self.is_cleaning_up = True
        plan = self.execution_plan
        alert_name = plan.alert_name if plan else None

        await self._publish_event(
            SimulationStatus.CLEANING_UP, "Restoring target back to baseline..."
        )

        cleanup_error: CleanupError | None = None
        if plan:
            injector = FAULTS.get(plan.fault_type)
            if not injector:
                await self._publish_event(
                    SimulationStatus.FAILED, "No injector found for teardown."
                )
            else:
                # New hook for faults that need imperative cleanup (like deleting files) before the patch
                if hasattr(injector, "pre_cleanup_action"):
                    await self._publish_event(
                        SimulationStatus.CLEANING_UP,
                        f"Executing: Pre-cleanup actions for {plan.fault_type}",
                    )
                    await injector.pre_cleanup_action(
                        self.k8s,
                        plan.baseline.name,
                        plan.baseline.namespace,
                        plan.parameters,
                    )

                cleanup_patch = injector.get_cleanup_patch(
                    plan.target_container_name, plan.baseline
                )

                try:
                    await self._publish_event(
                        SimulationStatus.CLEANING_UP,
                        f"Executing: Reverting deployment {plan.baseline.name} via injector cleanup patch",
                    )
                    await self.k8s.patch_deployment(
                        plan.baseline.name, plan.baseline.namespace, cleanup_patch
                    )

                    # Give the deployment controller a moment to process the patch
                    # so it doesn't instantly recreate the deleted bad replicaset.
                    await asyncio.sleep(2)

                    # Generic stuck replicaset cleanup
                    stuck_identifiers = injector.get_stuck_replicaset_identifiers(plan.parameters)
                    if stuck_identifiers:
                        await self._publish_event(
                            SimulationStatus.CLEANING_UP,
                            f"Executing: Scanning for stuck ReplicaSets matching {stuck_identifiers}",
                        )
                        rs_list = await self.k8s.list_namespaced_replica_set(
                            namespace=plan.baseline.namespace,
                            label_selector=f"app={plan.baseline.name}",
                        )
                        for rs in rs_list.get("items", []):
                            rs_name = rs.get("metadata", {}).get("name")
                            rs_containers = (
                                rs.get("spec", {})
                                .get("template", {})
                                .get("spec", {})
                                .get("containers", [])
                            )
                            for c in rs_containers:
                                matches = True
                                for key, stuck_value in stuck_identifiers.items():
                                    c_val = c.get(key)
                                    if c_val != stuck_value:
                                        matches = False
                                        break
                                if matches:
                                    await self._publish_event(
                                        SimulationStatus.CLEANING_UP,
                                        f"Executing: Deleting stuck ReplicaSet {rs_name}",
                                    )
                                    await self.k8s.delete_namespaced_replica_set(
                                        rs_name, plan.baseline.namespace
                                    )
                                    break
                except Exception as e:
                    cleanup_error = CleanupError(f"Teardown failed: {e}")
                    logger.error(str(cleanup_error))

        if alert_name:
            await self._publish_event(
                SimulationStatus.CLEANING_UP, f"Waiting for Grafana alert {alert_name} to clear..."
            )
            cleared = await self.grafana.wait_for_alert_state(
                alert_name=alert_name,
                should_be_firing=False,
                timeout_seconds=ALERT_CLEAR_TIMEOUT_SECONDS,
                poll_interval_seconds=5,
                matchers=plan.alert_matchers if plan else None,
            )
            if not cleared:
                raise AlertClearTimeoutError(
                    f"Grafana alert '{alert_name}' did not clear within {ALERT_CLEAR_TIMEOUT_SECONDS} seconds after recovery."
                )

        if cleanup_error:
            raise cleanup_error

        await self._publish_event(
            SimulationStatus.COMPLETED, "Simulation finished and cluster restored."
        )
        return SimulationStatus.COMPLETED

    async def _run_state_machine(self):
        """The core state machine loop for a simulation run."""
        self.cancel_event = asyncio.Event()
        self.is_cleaning_up = False
        next_state = SimulationStatus.PENDING

        try:
            while self.is_running and next_state not in (SimulationStatus.COMPLETED, None):
                if next_state == SimulationStatus.PENDING:
                    next_state = await self._state_pending()
                elif next_state == SimulationStatus.BASELINE_CHECK:
                    next_state = await self._state_baseline_check()
                elif next_state == SimulationStatus.INJECTING:
                    next_state = await self._state_injecting()
                elif next_state == SimulationStatus.WAITING:
                    next_state = await self._state_waiting_manifestation(self.cancel_event)
                elif next_state == SimulationStatus.MANIFESTED:
                    next_state = await self._state_waiting_resolution(self.cancel_event)
                elif next_state == SimulationStatus.RESOLVED:
                    next_state = await self._state_verifying_stability()
                elif next_state in (SimulationStatus.VERIFIED, SimulationStatus.FAILED):
                    next_state = await self._state_cleanup(previous_state=next_state)

        except asyncio.CancelledError:
            self.cancel_event.set()
            if not self.is_cleaning_up:
                await self._state_cleanup(previous_state=SimulationStatus.FAILED)
            logger.error("Simulation cancelled")
        except OrchestratorError as e:
            self.cancel_event.set()
            logger.error(str(e))
            await self._publish_event(SimulationStatus.FAILED, str(e))
            if not self.is_cleaning_up:
                await self._state_cleanup(previous_state=SimulationStatus.FAILED)
        except Exception as e:
            self.cancel_event.set()
            logger.error(f"Engine error: {e}")
            await self._publish_event(SimulationStatus.FAILED, f"Engine error: {str(e)}")
            if not self.is_cleaning_up:
                await self._state_cleanup(previous_state=SimulationStatus.FAILED)
        finally:
            self.is_running = False
            self.is_cleaning_up = False
            if self._event_queue:
                await self._event_queue.put(None)

    async def event_generator(self, request: Request) -> AsyncGenerator[dict, None]:
        """Generator that yields SSE events from the internal queue."""
        if not self._event_queue:
            return

        try:
            while True:
                if await request.is_disconnected():
                    logger.info("Client disconnected from SSE stream.")
                    break

                # Wait for next event
                event_data = await self._event_queue.get()

                # Sentinel value for completion
                if event_data is None:
                    break

                yield {"event": "message", "data": json.dumps(event_data)}
        except asyncio.CancelledError:
            pass
