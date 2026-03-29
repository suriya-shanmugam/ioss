import asyncio
import os
from pathlib import Path

import httpx


ALERT_NAME_BY_FAULT_TYPE = {
    "CrashLoopBackOff": "PodCrashLoopBackOff",
    "OOMKilled": "PodOOMKilled",
    "ImagePullBackOff": "PodImagePullBackOff",
    "PendingResourceExhaustion": "PodFailedScheduling",
    "EndpointsNotReady": "PodEndpointsNotReady",
    "PVCFull": "PVCFull",
    "HPAMaxReplicasReached": "HPAMaxReplicasReached",
}


class GrafanaAlertMonitor:
    def __init__(self, tfvars_path: str | None = None):
        default_tfvars_path = Path(__file__).resolve().parent.parent / "terraform" / "terraform.tfvars"
        self.tfvars_path = Path(tfvars_path) if tfvars_path else default_tfvars_path
        self.base_url = None
        self.api_key = None

    def initialize(self):
        self.base_url = os.getenv("GRAFANA_MCP_URL")
        self.api_key = os.getenv("GRAFANA_MCP_API_KEY")

        if self.base_url and self.api_key:
            return

        values = self._load_tfvars()
        self.base_url = self.base_url or values.get("grafana_mcp_url")
        self.api_key = self.api_key or values.get("grafana_mcp_api_key")

        if not self.base_url or not self.api_key:
            raise RuntimeError("Grafana credentials are missing. Set GRAFANA_MCP_URL and GRAFANA_MCP_API_KEY or populate terraform/terraform.tfvars.")

    def alert_name_for_fault(self, fault_type: str) -> str:
        alert_name = ALERT_NAME_BY_FAULT_TYPE.get(fault_type)
        if not alert_name:
            raise RuntimeError(f"No Grafana alert mapping defined for fault type '{fault_type}'.")
        return alert_name

    async def is_alert_firing(self, alert_name: str) -> bool:
        alerts = await self._get_alertmanager_alerts()
        for alert in alerts:
            labels = alert.get("labels", {})
            status = alert.get("status", {})
            if labels.get("alertname") == alert_name and status.get("state") in {"active", "unprocessed"}:
                return True
        return False

    async def wait_for_alert_state(self, alert_name: str, should_be_firing: bool, timeout_seconds: int, poll_interval_seconds: int = 5) -> bool:
        deadline = asyncio.get_event_loop().time() + timeout_seconds
        while asyncio.get_event_loop().time() < deadline:
            is_firing = await self.is_alert_firing(alert_name)
            if is_firing == should_be_firing:
                return True
            await asyncio.sleep(poll_interval_seconds)
        return False

    async def _get_rules(self) -> dict:
        self._require_initialized()
        headers = {"Authorization": f"Bearer {self.api_key}"}
        url = f"{self.base_url.rstrip('/')}/api/prometheus/grafana/api/v1/rules"
        timeout = httpx.Timeout(30.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(url, headers=headers)
            response.raise_for_status()
            return response.json()

    async def _get_alertmanager_alerts(self) -> list[dict]:
        self._require_initialized()
        headers = {"Authorization": f"Bearer {self.api_key}"}
        url = f"{self.base_url.rstrip('/')}/api/alertmanager/grafana/api/v2/alerts"
        timeout = httpx.Timeout(30.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(url, headers=headers)
            response.raise_for_status()
            return response.json()

    def _require_initialized(self):
        if not self.base_url or not self.api_key:
            raise RuntimeError(
                "GrafanaAlertMonitor is not initialized. Call initialize() before querying alerts."
            )

    def _load_tfvars(self) -> dict[str, str]:
        if not self.tfvars_path.exists():
            raise RuntimeError(f"terraform.tfvars not found at {self.tfvars_path}")

        values = {}
        for raw_line in self.tfvars_path.read_text().splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"')
        return values
