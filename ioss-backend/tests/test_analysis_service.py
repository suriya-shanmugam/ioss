from unittest.mock import Mock

import httpx
import pytest
from ioss_common.workflow import IncidentStatus

from app.services import analysis_service


class FakeResponse:
    def __init__(self, payload, raise_for_status=None):
        self._payload = payload
        self._raise_for_status = raise_for_status

    def raise_for_status(self):
        if self._raise_for_status:
            raise self._raise_for_status

    def json(self):
        return self._payload


class FakeAsyncClient:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.post_calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, url, json, headers):
        self.post_calls.append({"url": url, "json": json, "headers": headers})
        if self.error:
            raise self.error
        return self.response


def make_client_factory(client):
    def _factory(config=None):
        return client

    return _factory


@pytest.mark.asyncio
async def test_call_agent_service_returns_early_without_url(
    sample_webhook, stub_config, monkeypatch
):
    stub_config.AGENT_SERVICE_URL = ""
    update = Mock()
    monkeypatch.setattr(analysis_service, "update_incident_analysis", update)

    await analysis_service.call_agent_service(
        "inc-123", sample_webhook, client_factory=Mock(), config=stub_config
    )

    update.assert_not_called()


@pytest.mark.asyncio
async def test_call_agent_service_marks_escalated_on_success_without_actions(
    sample_webhook, stub_config, monkeypatch
):
    client = FakeAsyncClient(
        response=FakeResponse({"insights": [{"type": "metric"}], "actions": []})
    )
    update = Mock()
    monkeypatch.setattr(analysis_service, "update_incident_analysis", update)

    await analysis_service.call_agent_service(
        "inc-123", sample_webhook, client_factory=make_client_factory(client), config=stub_config
    )

    assert client.post_calls[0]["url"] == "https://agent.example.com/webhook/sync"
    assert client.post_calls[0]["json"]["receiver"] == "grafana"
    assert update.call_args.kwargs["final_status"] == IncidentStatus.ESCALATED


@pytest.mark.asyncio
async def test_call_agent_service_marks_resolved_when_actions_returned(
    sample_webhook, stub_config, monkeypatch
):
    client = FakeAsyncClient(
        response=FakeResponse({"insights": [], "actions": [{"command": "restart"}]})
    )
    update = Mock()
    monkeypatch.setattr(analysis_service, "update_incident_analysis", update)

    await analysis_service.call_agent_service(
        "inc-123", sample_webhook, client_factory=make_client_factory(client), config=stub_config
    )

    assert update.call_args.kwargs["final_status"] == IncidentStatus.RESOLVED


@pytest.mark.asyncio
async def test_call_agent_service_adds_remediation_namespace_from_alert(
    sample_webhook, stub_config, monkeypatch
):
    stub_config.AGENT_REMEDIATE_ON_ALERT = True
    client = FakeAsyncClient(response=FakeResponse({"insights": [], "actions": []}))
    monkeypatch.setattr(analysis_service, "update_incident_analysis", Mock())

    await analysis_service.call_agent_service(
        "inc-123", sample_webhook, client_factory=make_client_factory(client), config=stub_config
    )

    assert client.post_calls[0]["json"]["remediate"] is True
    assert client.post_calls[0]["json"]["remediation_namespace"] == "payments"


@pytest.mark.asyncio
async def test_call_agent_service_timeout_updates_error(sample_webhook, stub_config, monkeypatch):
    client = FakeAsyncClient(error=httpx.TimeoutException("timeout"))
    update = Mock()
    monkeypatch.setattr(analysis_service, "update_incident_analysis", update)

    await analysis_service.call_agent_service(
        "inc-123", sample_webhook, client_factory=make_client_factory(client), config=stub_config
    )

    assert update.call_args.kwargs["final_status"] == IncidentStatus.FAILED
    assert (
        update.call_args.kwargs["summary"]
        == "Agent service timed out. Manual investigation required."
    )


@pytest.mark.asyncio
async def test_call_agent_service_http_error_updates_error(
    sample_webhook, stub_config, monkeypatch
):
    request = httpx.Request("POST", "https://agent.example.com/webhook/sync")
    response = httpx.Response(503, request=request)
    client = FakeAsyncClient(
        response=FakeResponse(
            {},
            raise_for_status=httpx.HTTPStatusError("boom", request=request, response=response),
        )
    )
    update = Mock()
    monkeypatch.setattr(analysis_service, "update_incident_analysis", update)

    await analysis_service.call_agent_service(
        "inc-123", sample_webhook, client_factory=make_client_factory(client), config=stub_config
    )

    assert update.call_args.kwargs["summary"] == "Agent service returned error: 503"
