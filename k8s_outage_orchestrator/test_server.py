from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from httpx import ASGITransport

from errors import CapabilityMismatchError
from orchestrator_types import DeploymentCapabilities
from server import app, engine


@pytest.fixture(autouse=True)
def reset_engine():
    # Reset engine state before each test
    engine.is_running = False
    engine.current_simulation_id = None
    engine.current_scenario = None

    # Mock K8s so it doesn't crash in the background
    engine.k8s = AsyncMock()
    engine.k8s.get_deployment.return_value = {
        "metadata": {"generation": 1},
        "spec": {
            "selector": {"matchLabels": {"app": "test-app"}},
            "replicas": 1,
            "template": {
                "metadata": {"labels": {"app": "test-app"}},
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
            "replicas": 1,
            "updatedReplicas": 1,
            "availableReplicas": 1,
        },
    }
    engine.k8s.inspect_deployment_capabilities.return_value = DeploymentCapabilities(
        container_names=["web"],
        target_container_name="web",
        target_container_found=True,
        service_names=["test-app"],
        pvc_mounts_by_container={"web": []},
        has_outage_tools=True,
    )
    engine.k8s.get_failing_pod_status.return_value = "Simulated Crash"
    engine.k8s.list_namespaced_replica_set.return_value = {"items": []}

    async def mocked_wait(*args, **kwargs):
        import asyncio

        await asyncio.sleep(0.5)
        return True

    engine.k8s.wait_for_deployment_ready.side_effect = mocked_wait
    engine.grafana = AsyncMock()
    engine.grafana.alert_name_for_fault = Mock(return_value="PodCrashLoopBackOff")
    engine.grafana.is_alert_firing.return_value = False
    engine.grafana.wait_for_alert_state.return_value = True


def get_valid_scenario_dict():
    return {
        "schema_version": "v1alpha1",
        "name": "test-scenario",
        "outage_type": "resolvable",
        "sla_seconds": 300,
        "stability_seconds": 0,
        "target": {"kind": "Deployment", "name": "test-app", "namespace": "default"},
        "fault": {
            "type": "CrashLoopBackOff",
            "parameters": {
                "container_name": "web",
                "crash_command": ["/bin/sh", "-c", "echo 'Crashing...'; sleep 1; exit 1"],
            },
        },
    }


@pytest.mark.asyncio
async def test_trigger_simulation_success():
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as async_client:
        response = await async_client.post("/api/v1/simulations", json=get_valid_scenario_dict())
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "PENDING"
        assert "id" in data
        assert engine.is_running is True
        # Let the engine finish to keep things clean
        await engine.background_task


@pytest.mark.asyncio
async def test_trigger_simulation_global_lock():
    # Simulate an already running engine
    engine.is_running = True

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as async_client:
        response = await async_client.post("/api/v1/simulations", json=get_valid_scenario_dict())
        assert response.status_code == 409
        assert "already running" in response.json()["detail"]


@pytest.mark.asyncio
async def test_trigger_simulation_invalid_payload():
    invalid_dict = get_valid_scenario_dict()
    invalid_dict.pop("target")  # missing required field

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as async_client:
        response = await async_client.post("/api/v1/simulations", json=invalid_dict)
        assert response.status_code == 422  # Unprocessable Entity from FastAPI Pydantic


@pytest.mark.asyncio
async def test_trigger_simulation_maps_orchestrator_error():
    original = engine.start_simulation
    try:
        engine.start_simulation = AsyncMock(side_effect=CapabilityMismatchError("bad target"))

        transport = ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as async_client:
            response = await async_client.post(
                "/api/v1/simulations", json=get_valid_scenario_dict()
            )
            assert response.status_code == 400
            assert response.json()["detail"] == "bad target"
    finally:
        engine.start_simulation = original


@pytest.mark.asyncio
async def test_stream_simulation_invalid_id():
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as async_client:
        response = await async_client.get("/api/v1/simulations/invalid-uuid/stream")
        assert response.status_code == 404
