from unittest.mock import AsyncMock

import pytest

from k8s import K8sManager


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
    )
