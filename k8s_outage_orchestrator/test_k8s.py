from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from k8s import K8sManager
from orchestrator_types import PvcMount, ReadinessProbeType


@pytest.mark.asyncio
async def test_refresh_rebuilds_api_clients(monkeypatch):
    manager = K8sManager()
    existing_client = AsyncMock()
    manager._api_client = existing_client

    load_kube_config = AsyncMock()
    api_client = object()
    apps_api = object()
    core_api = object()
    autoscaling_api = object()

    monkeypatch.setattr("k8s.config.load_kube_config", load_kube_config)
    monkeypatch.setattr("k8s.client.ApiClient", lambda: api_client)
    monkeypatch.setattr("k8s.client.AppsV1Api", lambda client_arg: apps_api)
    monkeypatch.setattr("k8s.client.CoreV1Api", lambda client_arg: core_api)
    monkeypatch.setattr("k8s.client.AutoscalingV2Api", lambda client_arg: autoscaling_api)

    await manager.refresh()

    existing_client.close.assert_awaited_once()
    load_kube_config.assert_awaited_once()
    assert manager._api_client is api_client
    assert manager.v1_apps is apps_api
    assert manager.v1_core is core_api
    assert manager.v2_autoscaling is autoscaling_api


@pytest.mark.asyncio
async def test_patch_deployment_uses_strategic_merge_patch():
    manager = K8sManager()
    manager.v1_apps = AsyncMock()

    patch = {"spec": {"template": {"spec": {"containers": [{"name": "server"}]}}}}

    await manager.patch_deployment("frontend", "online-boutique", patch)

    manager.v1_apps.patch_namespaced_deployment.assert_awaited_once_with(
        "frontend",
        "online-boutique",
        body=patch,
        _content_type="application/strategic-merge-patch+json",
        field_manager="outage-orchestrator",
    )


def test_deployment_label_selector_uses_match_labels():
    manager = K8sManager()

    deployment = {
        "metadata": {"name": "cartservice"},
        "spec": {
            "selector": {
                "matchLabels": {
                    "app": "cartservice",
                    "tier": "backend",
                }
            }
        },
    }

    assert manager.deployment_label_selector(deployment) == "app=cartservice,tier=backend"


def test_deployment_label_selector_requires_match_labels():
    manager = K8sManager()

    with pytest.raises(RuntimeError, match="spec.selector.matchLabels"):
        manager.deployment_label_selector({"metadata": {"name": "cartservice"}, "spec": {}})


@pytest.mark.asyncio
async def test_list_deployment_pods_uses_deployment_selector():
    manager = K8sManager()
    manager.get_deployment = AsyncMock(
        return_value={
            "metadata": {"name": "checkoutservice"},
            "spec": {"selector": {"matchLabels": {"app": "checkoutservice", "version": "v1"}}},
        }
    )
    manager.v1_core = SimpleNamespace(list_namespaced_pod=AsyncMock(return_value="pod-list"))

    pods = await manager.list_deployment_pods("checkoutservice", "online-boutique")

    assert pods == "pod-list"
    manager.get_deployment.assert_awaited_once_with("checkoutservice", "online-boutique")
    manager.v1_core.list_namespaced_pod.assert_awaited_once_with(
        namespace="online-boutique",
        label_selector="app=checkoutservice,version=v1",
    )


@pytest.mark.asyncio
async def test_get_failing_pod_status_uses_deployment_selector():
    manager = K8sManager()
    manager.list_deployment_pods = AsyncMock(
        return_value=SimpleNamespace(
            items=[
                SimpleNamespace(
                    metadata=SimpleNamespace(name="checkoutservice-123", deletion_timestamp=None),
                    status=SimpleNamespace(
                        phase="Pending",
                        conditions=[
                            SimpleNamespace(
                                type="PodScheduled",
                                status="False",
                                reason="Unschedulable",
                                message="Insufficient cpu",
                            )
                        ],
                        container_statuses=None,
                    ),
                )
            ]
        )
    )

    status = await manager.get_failing_pod_status("checkoutservice", "online-boutique")

    assert status == "Pod checkoutservice-123 is Unschedulable: Insufficient cpu"
    manager.list_deployment_pods.assert_awaited_once_with("checkoutservice", "online-boutique")


@pytest.mark.asyncio
async def test_inspect_deployment_capabilities_finds_services_hpas_pvcs_and_tools():
    manager = K8sManager()
    deployment = {
        "metadata": {"name": "frontend"},
        "spec": {
            "selector": {"matchLabels": {"app": "frontend"}},
            "template": {
                "metadata": {"labels": {"app": "frontend"}},
                "spec": {
                    "containers": [
                        {
                            "name": "server",
                            "image": "example/frontend:latest",
                            "readinessProbe": {"httpGet": {"path": "/_healthz", "port": 8080}},
                            "volumeMounts": [
                                {"name": "frontend-data", "mountPath": "/mnt/data"},
                                {"name": "outage-tools", "mountPath": "/tools"},
                            ],
                        }
                    ],
                    "initContainers": [
                        {
                            "name": "install-tools",
                            "volumeMounts": [{"name": "outage-tools", "mountPath": "/tools"}],
                        }
                    ],
                    "volumes": [
                        {
                            "name": "frontend-data",
                            "persistentVolumeClaim": {"claimName": "frontend-data"},
                        },
                        {"name": "outage-tools"},
                    ],
                },
            },
        },
    }

    manager.v1_core = SimpleNamespace(
        list_namespaced_service=AsyncMock(
            return_value=SimpleNamespace(
                items=[
                    SimpleNamespace(
                        metadata=SimpleNamespace(name="frontend"),
                        spec=SimpleNamespace(selector={"app": "frontend"}),
                    ),
                    SimpleNamespace(
                        metadata=SimpleNamespace(name="other"),
                        spec=SimpleNamespace(selector={"app": "other"}),
                    ),
                ]
            )
        )
    )
    manager.v2_autoscaling = SimpleNamespace(
        list_namespaced_horizontal_pod_autoscaler=AsyncMock(
            return_value=SimpleNamespace(
                items=[
                    SimpleNamespace(
                        metadata=SimpleNamespace(name="frontend"),
                        spec=SimpleNamespace(
                            scale_target_ref=SimpleNamespace(kind="Deployment", name="frontend")
                        ),
                    ),
                    SimpleNamespace(
                        metadata=SimpleNamespace(name="checkout"),
                        spec=SimpleNamespace(
                            scale_target_ref=SimpleNamespace(
                                kind="Deployment", name="checkoutservice"
                            )
                        ),
                    ),
                ]
            )
        )
    )

    capabilities = await manager.inspect_deployment_capabilities(
        "frontend",
        "online-boutique",
        target_container_name="server",
        deployment=deployment,
    )

    assert capabilities.container_names == ["server"]
    assert capabilities.target_container_found is True
    assert capabilities.service_names == ["frontend"]
    assert capabilities.hpa_names == ["frontend"]
    assert capabilities.target_container_pvc_mounts == [
        PvcMount(
            volume_name="frontend-data",
            mount_path="/mnt/data",
            claim_name="frontend-data",
        )
    ]
    assert capabilities.target_container_readiness_probe_type == ReadinessProbeType.HTTP_GET
    assert capabilities.has_outage_tools is True
