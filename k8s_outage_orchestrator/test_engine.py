import asyncio
from unittest.mock import AsyncMock, Mock, patch

import pytest

from engine import ScenarioEngine
from models import (
    EndpointsNotReadyParameters,
    Fault,
    OutageType,
    PVCFullParameters,
    ScenarioDef,
    SimulationStatus,
    Target,
)
from orchestrator_types import (
    AlertMatcher,
    DeploymentCapabilities,
    PvcMount,
    ReadinessProbeType,
    SimulationBaseline,
)


def make_capabilities(
    *,
    container_names,
    service_names=None,
    hpa_names=None,
    pvc_mounts_by_container=None,
    readiness_probe_type_by_container=None,
    has_outage_tools=False,
    target_container_name=None,
    target_container_found=False,
):
    return DeploymentCapabilities(
        container_names=list(container_names),
        service_names=list(service_names or []),
        hpa_names=list(hpa_names or []),
        pvc_mounts_by_container=dict(pvc_mounts_by_container or {}),
        readiness_probe_type_by_container=dict(readiness_probe_type_by_container or {}),
        has_outage_tools=has_outage_tools,
        target_container_name=target_container_name,
        target_container_found=target_container_found,
    )


@pytest.fixture
def sample_scenario():
    return ScenarioDef(
        schema_version="v1alpha1",
        name="test-crashloop",
        outage_type=OutageType.RESOLVABLE,
        sla_seconds=2,
        stability_seconds=0,
        target=Target(kind="Deployment", name="frontend", namespace="testing"),
        fault=Fault(
            type="CrashLoopBackOff",
            parameters={
                "container_name": "web",
                "crash_command": [
                    "/tools/busybox",
                    "sh",
                    "-c",
                    "echo 'Crashing...'; sleep 1; exit 1",
                ],
            },
        ),
    )


@pytest.mark.asyncio
async def test_engine_happy_path(sample_scenario):
    engine = ScenarioEngine()
    engine.grafana = AsyncMock()
    engine.grafana.alert_name_for_fault = Mock(return_value="PodCrashLoopBackOff")
    engine.grafana.is_alert_firing.return_value = False
    engine.grafana.wait_for_alert_state.return_value = True

    # Mock the K8sManager
    engine.k8s = AsyncMock()
    engine.k8s.get_deployment.return_value = {
        "metadata": {"generation": 1},
        "spec": {
            "selector": {"matchLabels": {"app": "frontend"}},
            "replicas": 3,
            "template": {
                "metadata": {"labels": {"app": "frontend"}},
                "spec": {
                    "containers": [
                        {
                            "name": "web",
                            "image": "nginx:good",
                            "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                        }
                    ],
                    "initContainers": [
                        {
                            "name": "install-tools",
                            "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                        }
                    ],
                    "volumes": [{"name": "outage-tools"}],
                },
            },
        },
        "status": {
            "observedGeneration": 1,
            "updatedReplicas": 3,
            "replicas": 3,
            "availableReplicas": 3,
        },
    }
    engine.k8s.inspect_deployment_capabilities.return_value = make_capabilities(
        container_names=["web"],
        target_container_name="web",
        target_container_found=True,
        service_names=["frontend"],
        hpa_names=["frontend"],
        pvc_mounts_by_container={"web": []},
        has_outage_tools=True,
    )
    engine.k8s.wait_for_fault_manifestation.return_value = (
        True  # Simulate fault immediately manifesting
    )
    engine.k8s.wait_for_deployment_ready.return_value = True  # Simulate AI immediately fixing it
    engine.k8s.list_namespaced_replica_set.return_value = {"items": []}  # Empty RS list
    engine.k8s.get_failing_pod_status.return_value = "Simulated Crash"

    # Run simulation
    await engine.start_simulation(sample_scenario)
    engine.k8s.refresh.assert_awaited_once()

    # Wait for the background task to complete
    await engine.background_task

    # Assert state transitions
    assert engine.status == SimulationStatus.COMPLETED
    assert engine.is_running is False

    # Assert K8s calls were made correctly
    engine.k8s.get_deployment.assert_called_once_with("frontend", "testing")

    # Assert Injection Patch
    expected_patch = {
        "spec": {
            "template": {
                "spec": {
                    "containers": [
                        {
                            "name": "web",
                            "command": [
                                "/tools/busybox",
                                "sh",
                                "-c",
                                "echo 'Crashing...'; sleep 1; exit 1",
                            ],
                            "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                        }
                    ],
                    "initContainers": [
                        {
                            "name": "install-tools",
                            "image": "busybox:1.36.1-musl",
                            "command": [
                                "/bin/sh",
                                "-c",
                                "cp /bin/busybox /tools/busybox && chmod +x /tools/busybox",
                            ],
                            "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                        }
                    ],
                    "volumes": [{"name": "outage-tools", "emptyDir": {}}],
                }
            }
        }
    }
    engine.k8s.patch_deployment.assert_any_call("frontend", "testing", expected_patch)

    # Assert Cleanup Patch
    expected_cleanup_patch = {
        "spec": {
            "template": {
                "spec": {
                    "$patch": "replace",
                    "containers": [
                        {
                            "name": "web",
                            "image": "nginx:good",
                            "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                        }
                    ],
                    "initContainers": [
                        {
                            "name": "install-tools",
                            "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                        }
                    ],
                    "volumes": [{"name": "outage-tools"}],
                }
            }
        }
    }
    # During teardown, there's also the delay for replica set cleanup.
    # We just need to assert that the reversion patch actually triggered.
    try:
        engine.k8s.patch_deployment.assert_any_call("frontend", "testing", expected_cleanup_patch)
    except AssertionError:
        pytest.fail(
            f"Could not find exact cleanup patch call among {engine.k8s.patch_deployment.call_args_list}"
        )


@pytest.mark.asyncio
async def test_engine_sla_timeout(sample_scenario):
    engine = ScenarioEngine()
    engine.grafana = AsyncMock()
    engine.grafana.alert_name_for_fault = Mock(return_value="PodCrashLoopBackOff")
    engine.grafana.is_alert_firing.return_value = False
    engine.grafana.wait_for_alert_state.return_value = True
    # Mock K8s
    engine.k8s = AsyncMock()
    engine.k8s.get_deployment.return_value = {
        "spec": {
            "selector": {"matchLabels": {"app": "frontend"}},
            "replicas": 1,
            "template": {
                "metadata": {"labels": {"app": "frontend"}},
                "spec": {
                    "containers": [
                        {
                            "name": "web",
                            "image": "nginx:good",
                            "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                        }
                    ],
                    "initContainers": [
                        {
                            "name": "install-tools",
                            "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                        }
                    ],
                    "volumes": [{"name": "outage-tools"}],
                },
            },
        }
    }
    engine.k8s.inspect_deployment_capabilities.return_value = make_capabilities(
        container_names=["web"],
        target_container_name="web",
        target_container_found=True,
        service_names=["frontend"],
        hpa_names=["frontend"],
        pvc_mounts_by_container={"web": []},
        has_outage_tools=True,
    )

    engine.k8s.wait_for_fault_manifestation.return_value = True
    engine.k8s.list_namespaced_replica_set.return_value = {"items": []}
    engine.k8s.get_failing_pod_status.return_value = "Simulated Crash"

    # Simulate a timeout by raising asyncio.TimeoutError after a tiny delay
    # to avoid starving the event loop and causing an infinite tight loop
    async def mock_wait_timeout(*args, **kwargs):
        await asyncio.sleep(0.1)
        raise asyncio.TimeoutError()

    engine.k8s.wait_for_deployment_ready.side_effect = mock_wait_timeout

    # Run simulation
    await engine.start_simulation(sample_scenario)
    await engine.background_task

    # Assert the final state indicates completion (engine resets lock) but the stream would have yielded FAILED before CLEANING_UP
    assert engine.is_running is False
    assert (
        engine.status == SimulationStatus.COMPLETED
    )  # The final state of the engine is always completed after teardown

    # Ensure Teardown STILL HAPPENED despite the failure!
    expected_cleanup_patch = {
        "spec": {
            "template": {
                "spec": {
                    "$patch": "replace",
                    "containers": [
                        {
                            "name": "web",
                            "image": "nginx:good",
                            "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                        }
                    ],
                    "initContainers": [
                        {
                            "name": "install-tools",
                            "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                        }
                    ],
                    "volumes": [{"name": "outage-tools"}],
                }
            }
        }
    }
    try:
        engine.k8s.patch_deployment.assert_any_call("frontend", "testing", expected_cleanup_patch)
    except AssertionError:
        pytest.fail(
            f"Could not find exact cleanup patch call among {engine.k8s.patch_deployment.call_args_list}"
        )


@pytest.mark.asyncio
async def test_engine_invalid_fault_type(sample_scenario):
    sample_scenario.fault.type = "UnknownFault"
    engine = ScenarioEngine()
    engine.grafana = AsyncMock()
    engine.grafana.alert_name_for_fault = Mock(return_value="UnknownAlert")
    engine.grafana.is_alert_firing.return_value = False
    engine.grafana.wait_for_alert_state.return_value = True
    engine.k8s = AsyncMock()
    engine.k8s.get_deployment.return_value = {
        "spec": {
            "selector": {"matchLabels": {"app": "frontend"}},
            "replicas": 1,
            "template": {
                "metadata": {"labels": {"app": "frontend"}},
                "spec": {
                    "containers": [
                        {
                            "name": "web",
                            "image": "nginx:good",
                            "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                        }
                    ],
                    "initContainers": [
                        {
                            "name": "install-tools",
                            "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                        }
                    ],
                    "volumes": [{"name": "outage-tools"}],
                },
            },
        }
    }
    engine.k8s.inspect_deployment_capabilities.return_value = make_capabilities(
        container_names=["web"],
        target_container_name="web",
        target_container_found=True,
        service_names=["frontend"],
        hpa_names=["frontend"],
        pvc_mounts_by_container={"web": []},
        has_outage_tools=True,
    )

    await engine.start_simulation(sample_scenario)
    await engine.background_task

    assert engine.is_running is False

    # If the fault type is wrong, NO patches should execute at all.
    engine.k8s.patch_deployment.assert_not_called()


@pytest.mark.asyncio
async def test_engine_manifestation_timeout(sample_scenario):
    engine = ScenarioEngine()
    engine.grafana = AsyncMock()
    engine.grafana.alert_name_for_fault = Mock(return_value="PodCrashLoopBackOff")
    engine.grafana.is_alert_firing.return_value = False
    engine.grafana.wait_for_alert_state.side_effect = [False, True]
    engine.k8s = AsyncMock()
    engine.k8s.get_deployment.return_value = {
        "spec": {
            "selector": {"matchLabels": {"app": "frontend"}},
            "replicas": 1,
            "template": {
                "metadata": {"labels": {"app": "frontend"}},
                "spec": {
                    "containers": [
                        {
                            "name": "web",
                            "image": "nginx:good",
                            "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                        }
                    ],
                    "initContainers": [
                        {
                            "name": "install-tools",
                            "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                        }
                    ],
                    "volumes": [{"name": "outage-tools"}],
                },
            },
        }
    }
    engine.k8s.inspect_deployment_capabilities.return_value = make_capabilities(
        container_names=["web"],
        target_container_name="web",
        target_container_found=True,
        service_names=["frontend"],
        hpa_names=["frontend"],
        pvc_mounts_by_container={"web": []},
        has_outage_tools=True,
    )

    # Simulate Kubernetes evidence appearing, but the corresponding alert never firing.
    engine.k8s.list_namespaced_replica_set.return_value = {"items": []}
    engine.k8s.get_failing_pod_status.return_value = "Simulated Crash"
    engine.grafana.wait_for_alert_state.return_value = False

    await engine.start_simulation(sample_scenario)
    await engine.background_task

    assert engine.is_running is False
    assert engine.status == SimulationStatus.COMPLETED

    # Teardown should still be called even if manifestation failed!
    expected_cleanup_patch = {
        "spec": {
            "template": {
                "spec": {
                    "$patch": "replace",
                    "containers": [
                        {
                            "name": "web",
                            "image": "nginx:good",
                            "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                        }
                    ],
                    "initContainers": [
                        {
                            "name": "install-tools",
                            "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                        }
                    ],
                    "volumes": [{"name": "outage-tools"}],
                }
            }
        }
    }
    try:
        engine.k8s.patch_deployment.assert_any_call("frontend", "testing", expected_cleanup_patch)
    except AssertionError:
        pytest.fail(
            f"Could not find exact cleanup patch call among {engine.k8s.patch_deployment.call_args_list}"
        )


@pytest.mark.asyncio
async def test_engine_allows_fault_when_tools_will_be_injected(sample_scenario):
    engine = ScenarioEngine()
    engine.grafana = AsyncMock()
    engine.grafana.alert_name_for_fault = Mock(return_value="PodCrashLoopBackOff")
    engine.grafana.is_alert_firing.return_value = False
    engine.grafana.wait_for_alert_state.return_value = True
    engine.k8s = AsyncMock()
    engine.k8s.get_deployment.return_value = {
        "spec": {
            "selector": {"matchLabels": {"app": "cartservice"}},
            "replicas": 1,
            "template": {
                "metadata": {"labels": {"app": "cartservice"}},
                "spec": {"containers": [{"name": "web", "image": "nginx:good"}]},
            },
        }
    }
    engine.k8s.inspect_deployment_capabilities.return_value = make_capabilities(
        container_names=["web"],
        target_container_name="web",
        target_container_found=True,
        service_names=["cartservice"],
        pvc_mounts_by_container={"web": []},
    )
    engine.k8s.get_failing_pod_status.return_value = "Simulated Crash"
    engine.k8s.wait_for_deployment_ready.return_value = True
    engine.k8s.list_namespaced_replica_set.return_value = {"items": []}

    await engine.start_simulation(sample_scenario)
    await engine.background_task

    engine.k8s.patch_deployment.assert_called()
    assert engine.is_running is False
    assert engine.status == SimulationStatus.COMPLETED


@pytest.mark.asyncio
async def test_shutdown_waits_for_cancelled_background_cleanup():
    engine = ScenarioEngine()
    engine.k8s = AsyncMock()
    events = []

    async def simulated_run():
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            events.append("cleanup_started")
            await asyncio.sleep(0)
            events.append("cleanup_finished")
            raise

    async def mocked_k8s_shutdown():
        assert events == ["cleanup_started", "cleanup_finished"]

    engine.k8s.shutdown.side_effect = mocked_k8s_shutdown
    engine.background_task = asyncio.create_task(simulated_run())
    await asyncio.sleep(0)

    await engine.shutdown()

    engine.k8s.shutdown.assert_awaited_once()


def test_build_alert_matchers_for_pod_state_fault():
    engine = ScenarioEngine()
    scenario = ScenarioDef(
        schema_version="v1alpha1",
        name="adservice-crashloop",
        outage_type=OutageType.RESOLVABLE,
        sla_seconds=15,
        stability_seconds=0,
        target=Target(kind="Deployment", name="adservice", namespace="online-boutique"),
        fault=Fault(type="CrashLoopBackOff", parameters={"container_name": "server"}),
    )

    matchers = engine._build_alert_matchers(
        scenario,
        make_capabilities(
            container_names=["server"],
            target_container_name="server",
            target_container_found=True,
            service_names=["adservice"],
        ),
    )

    assert matchers == AlertMatcher(
        namespace="online-boutique",
        exact_labels={"container": "server"},
        pod_prefixes=["adservice-"],
    )


@pytest.mark.asyncio
async def test_engine_uses_targeted_alert_matchers(sample_scenario):
    engine = ScenarioEngine()
    engine.grafana = AsyncMock()
    engine.grafana.alert_name_for_fault = Mock(return_value="PodCrashLoopBackOff")
    engine.grafana.is_alert_firing.return_value = False
    engine.grafana.wait_for_alert_state.return_value = True
    engine.k8s = AsyncMock()
    engine.k8s.get_deployment.return_value = {
        "spec": {
            "selector": {"matchLabels": {"app": "frontend"}},
            "replicas": 1,
            "template": {
                "metadata": {"labels": {"app": "frontend"}},
                "spec": {"containers": [{"name": "web", "image": "nginx:good"}]},
            },
        }
    }
    engine.k8s.inspect_deployment_capabilities.return_value = make_capabilities(
        container_names=["web"],
        target_container_name="web",
        target_container_found=True,
        service_names=["frontend"],
        pvc_mounts_by_container={"web": []},
    )
    engine.k8s.get_failing_pod_status.return_value = "Simulated Crash"
    engine.k8s.wait_for_deployment_ready.return_value = True
    engine.k8s.list_namespaced_replica_set.return_value = {"items": []}

    await engine.start_simulation(sample_scenario)
    await engine.background_task

    expected_matchers = AlertMatcher(
        namespace="testing",
        exact_labels={"container": "web"},
        pod_prefixes=["frontend-"],
    )
    engine.grafana.is_alert_firing.assert_awaited_once_with(
        "PodCrashLoopBackOff",
        matchers=expected_matchers,
    )
    engine.grafana.wait_for_alert_state.assert_any_await(
        alert_name="PodCrashLoopBackOff",
        should_be_firing=True,
        timeout_seconds=180,
        poll_interval_seconds=5,
        matchers=expected_matchers,
    )
    engine.grafana.wait_for_alert_state.assert_any_await(
        alert_name="PodCrashLoopBackOff",
        should_be_firing=False,
        timeout_seconds=300,
        poll_interval_seconds=5,
        matchers=expected_matchers,
    )


@pytest.mark.asyncio
async def test_engine_auto_resolves_single_container_for_generic_fault():
    scenario = ScenarioDef(
        schema_version="v1alpha1",
        name="crashloop",
        outage_type=OutageType.RESOLVABLE,
        sla_seconds=2,
        stability_seconds=0,
        target=Target(kind="Deployment", name="adservice", namespace="testing"),
        fault=Fault(
            type="CrashLoopBackOff",
            parameters={
                "crash_command": [
                    "/tools/busybox",
                    "sh",
                    "-c",
                    "echo 'Crashing...'; sleep 1; exit 1",
                ],
            },
        ),
    )
    engine = ScenarioEngine()
    engine.grafana = AsyncMock()
    engine.grafana.alert_name_for_fault = Mock(return_value="PodCrashLoopBackOff")
    engine.grafana.is_alert_firing.return_value = False
    engine.grafana.wait_for_alert_state.return_value = True
    engine.k8s = AsyncMock()
    engine.k8s.get_deployment.return_value = {
        "spec": {
            "selector": {"matchLabels": {"app": "adservice"}},
            "replicas": 1,
            "template": {
                "metadata": {"labels": {"app": "adservice"}},
                "spec": {"containers": [{"name": "server", "image": "nginx:good"}]},
            },
        }
    }
    engine.k8s.inspect_deployment_capabilities.return_value = make_capabilities(
        container_names=["server"],
        service_names=["adservice"],
        pvc_mounts_by_container={"server": []},
        readiness_probe_type_by_container={"server": ReadinessProbeType.HTTP_GET},
    )
    engine.k8s.get_failing_pod_status.return_value = "Simulated Crash"
    engine.k8s.wait_for_deployment_ready.return_value = True
    engine.k8s.list_namespaced_replica_set.return_value = {"items": []}

    await engine.start_simulation(scenario)
    await engine.background_task

    assert engine.baseline.resolved_target_container_name == "server"
    patch_args = engine.k8s.patch_deployment.call_args_list[0].args
    assert patch_args[2]["spec"]["template"]["spec"]["containers"][0]["name"] == "server"


@pytest.mark.asyncio
async def test_engine_rejects_unsupported_generic_target():
    scenario = ScenarioDef(
        schema_version="v1alpha1",
        name="crashloop-loadgenerator",
        outage_type=OutageType.RESOLVABLE,
        sla_seconds=2,
        stability_seconds=0,
        target=Target(kind="Deployment", name="loadgenerator", namespace="testing"),
        fault=Fault(
            type="CrashLoopBackOff",
            parameters={
                "crash_command": [
                    "/tools/busybox",
                    "sh",
                    "-c",
                    "echo 'Crashing...'; sleep 1; exit 1",
                ],
            },
        ),
    )
    engine = ScenarioEngine()
    engine.grafana = AsyncMock()
    engine.grafana.alert_name_for_fault = Mock(return_value="PodCrashLoopBackOff")
    engine.grafana.is_alert_firing.return_value = False
    engine.grafana.wait_for_alert_state.return_value = True
    engine.k8s = AsyncMock()
    engine.k8s.get_deployment.return_value = {
        "spec": {
            "selector": {"matchLabels": {"app": "loadgenerator"}},
            "replicas": 1,
            "template": {
                "metadata": {"labels": {"app": "loadgenerator"}},
                "spec": {"containers": [{"name": "main", "image": "nginx:good"}]},
            },
        }
    }
    engine.k8s.inspect_deployment_capabilities.return_value = make_capabilities(
        container_names=["main"],
        pvc_mounts_by_container={"main": []},
        readiness_probe_type_by_container={"main": None},
    )

    await engine.start_simulation(scenario)
    await engine.background_task

    engine.k8s.patch_deployment.assert_not_called()
    assert engine.status == SimulationStatus.COMPLETED


@pytest.mark.asyncio
async def test_start_simulation_clears_stale_baseline():
    scenario = ScenarioDef(
        schema_version="v1alpha1",
        name="crashloop",
        outage_type=OutageType.RESOLVABLE,
        sla_seconds=2,
        stability_seconds=0,
        target=Target(kind="Deployment", name="loadgenerator", namespace="testing"),
        fault=Fault(
            type="CrashLoopBackOff",
            parameters={
                "crash_command": [
                    "/tools/busybox",
                    "sh",
                    "-c",
                    "echo 'Crashing...'; sleep 1; exit 1",
                ],
            },
        ),
    )
    engine = ScenarioEngine()
    engine.baseline = SimulationBaseline(
        name="stale-deployment",
        namespace="testing",
        original_image=None,
        original_command=None,
        original_resources=None,
        original_readiness_probe=None,
        original_template_spec={},
        expected_replicas=1,
        alert_matchers=AlertMatcher(),
        resolved_target_container_name=None,
    )
    engine.grafana = AsyncMock()
    engine.grafana.alert_name_for_fault = Mock(return_value="PodCrashLoopBackOff")
    engine.grafana.is_alert_firing.return_value = False
    engine.grafana.wait_for_alert_state.return_value = True
    engine.k8s = AsyncMock()
    engine.k8s.get_deployment.return_value = {
        "spec": {
            "selector": {"matchLabels": {"app": "loadgenerator"}},
            "replicas": 1,
            "template": {
                "metadata": {"labels": {"app": "loadgenerator"}},
                "spec": {"containers": [{"name": "main", "image": "nginx:good"}]},
            },
        }
    }
    engine.k8s.inspect_deployment_capabilities.return_value = make_capabilities(
        container_names=["main"],
        pvc_mounts_by_container={"main": []},
        readiness_probe_type_by_container={"main": None},
    )

    await engine.start_simulation(scenario)
    await engine.background_task

    engine.k8s.patch_deployment.assert_not_called()
    assert engine.baseline is None


@pytest.mark.asyncio
async def test_engine_rejects_endpoints_not_ready_for_grpc_probe():
    scenario = ScenarioDef(
        schema_version="v1alpha1",
        name="grpc-endpoints-not-ready",
        outage_type=OutageType.RESOLVABLE,
        sla_seconds=2,
        stability_seconds=0,
        target=Target(kind="Deployment", name="adservice", namespace="testing"),
        fault=Fault(
            type="EndpointsNotReady",
            parameters={
                "container_name": "server",
                "exec_command": ["/tools/busybox", "sh", "-c", "exit 1"],
            },
        ),
    )
    engine = ScenarioEngine()
    engine.grafana = AsyncMock()
    engine.grafana.alert_name_for_fault = Mock(return_value="PodEndpointsNotReady")
    engine.grafana.is_alert_firing.return_value = False
    engine.grafana.wait_for_alert_state.return_value = True
    engine.k8s = AsyncMock()
    engine.k8s.get_deployment.return_value = {
        "spec": {
            "selector": {"matchLabels": {"app": "adservice"}},
            "replicas": 1,
            "template": {
                "metadata": {"labels": {"app": "adservice"}},
                "spec": {"containers": [{"name": "server", "image": "nginx:good"}]},
            },
        }
    }
    engine.k8s.inspect_deployment_capabilities.return_value = make_capabilities(
        container_names=["server"],
        target_container_name="server",
        target_container_found=True,
        service_names=["adservice"],
        pvc_mounts_by_container={"server": []},
        readiness_probe_type_by_container={"server": ReadinessProbeType.GRPC},
    )

    await engine.start_simulation(scenario)
    await engine.background_task

    engine.k8s.patch_deployment.assert_not_called()
    assert engine.status == SimulationStatus.COMPLETED


@pytest.mark.asyncio
async def test_engine_auto_sets_default_exec_command_for_generic_endpoints_not_ready():
    scenario = ScenarioDef(
        schema_version="v1alpha1",
        name="endpoints-not-ready",
        outage_type=OutageType.RESOLVABLE,
        sla_seconds=2,
        stability_seconds=0,
        target=Target(kind="Deployment", name="frontend", namespace="testing"),
        fault=Fault(type="EndpointsNotReady", parameters={}),
    )
    engine = ScenarioEngine()
    engine.grafana = AsyncMock()
    engine.grafana.alert_name_for_fault = Mock(return_value="PodEndpointsNotReady")
    engine.grafana.is_alert_firing.return_value = False
    engine.grafana.wait_for_alert_state.return_value = True
    engine.k8s = AsyncMock()
    engine.k8s.get_deployment.return_value = {
        "spec": {
            "selector": {"matchLabels": {"app": "frontend"}},
            "replicas": 1,
            "template": {
                "metadata": {"labels": {"app": "frontend"}},
                "spec": {"containers": [{"name": "server", "image": "nginx:good"}]},
            },
        }
    }
    engine.k8s.inspect_deployment_capabilities.return_value = make_capabilities(
        container_names=["server"],
        service_names=["frontend"],
        pvc_mounts_by_container={"server": []},
        readiness_probe_type_by_container={"server": ReadinessProbeType.HTTP_GET},
    )
    engine.k8s.wait_for_deployment_ready.return_value = True
    engine.k8s.list_namespaced_replica_set.return_value = {"items": []}
    with patch("engine.FAULTS") as faults:
        injector = Mock()
        injector.get_injection_patch.return_value = {"spec": {"template": {"spec": {}}}}
        injector.get_cleanup_patch.return_value = {"spec": {"template": {"spec": {}}}}
        injector.check_manifestation = AsyncMock(return_value=True)
        injector.check_resolution = AsyncMock(return_value=None)
        injector.get_stuck_replicaset_identifiers.return_value = None
        injector.pre_cleanup_action = AsyncMock()
        faults.get.return_value = injector

        await engine.start_simulation(scenario)
        await engine.background_task

        assert isinstance(scenario.fault.parameters, EndpointsNotReadyParameters)
        assert scenario.fault.parameters.exec_command == [
            "/tools/busybox",
            "sh",
            "-c",
            "exit 1",
        ]


@pytest.mark.asyncio
async def test_engine_auto_resolves_single_pvc_for_pvc_full():
    scenario = ScenarioDef(
        schema_version="v1alpha1",
        name="pvc-full",
        outage_type=OutageType.RESOLVABLE,
        sla_seconds=2,
        stability_seconds=0,
        target=Target(kind="Deployment", name="frontend", namespace="testing"),
        fault=Fault(type="PVCFull", parameters={}),
    )
    engine = ScenarioEngine()
    engine.grafana = AsyncMock()
    engine.grafana.alert_name_for_fault = Mock(return_value="PVCFull")
    engine.grafana.is_alert_firing.return_value = False
    engine.grafana.wait_for_alert_state.return_value = True
    engine.k8s = AsyncMock()
    engine.k8s.get_deployment.return_value = {
        "spec": {
            "selector": {"matchLabels": {"app": "frontend"}},
            "replicas": 1,
            "template": {
                "metadata": {"labels": {"app": "frontend"}},
                "spec": {"containers": [{"name": "server", "image": "nginx:good"}]},
            },
        }
    }
    engine.k8s.inspect_deployment_capabilities.return_value = make_capabilities(
        container_names=["server"],
        service_names=["frontend"],
        hpa_names=["frontend"],
        pvc_mounts_by_container={
            "server": [
                PvcMount(
                    volume_name="frontend-data",
                    mount_path="/mnt/data",
                    claim_name="frontend-data",
                )
            ]
        },
        readiness_probe_type_by_container={"server": ReadinessProbeType.HTTP_GET},
    )
    engine.k8s.wait_for_deployment_ready.return_value = True
    engine.k8s.list_namespaced_replica_set.return_value = {"items": []}
    with patch("engine.FAULTS") as faults:
        pvc_injector = Mock()
        pvc_injector.get_injection_patch.return_value = {"spec": {"template": {"spec": {}}}}
        pvc_injector.get_cleanup_patch.return_value = {"spec": {"template": {"spec": {}}}}
        pvc_injector.check_manifestation = AsyncMock(return_value=True)
        pvc_injector.check_resolution = AsyncMock(return_value=None)
        pvc_injector.get_stuck_replicaset_identifiers.return_value = None
        pvc_injector.pre_cleanup_action = AsyncMock()
        faults.get.return_value = pvc_injector

        await engine.start_simulation(scenario)
        await engine.background_task

        assert isinstance(scenario.fault.parameters, PVCFullParameters)
        assert scenario.fault.parameters.volume_name == "frontend-data"
        assert scenario.fault.parameters.mount_path == "/mnt/data"
