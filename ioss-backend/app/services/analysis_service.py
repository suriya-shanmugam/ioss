import logging

import httpx
from ioss_common.workflow import IncidentStatus

from app.config import settings
from app.models.schemas import GrafanaWebhook
from app.services.incident_service import update_incident_analysis

logger = logging.getLogger(__name__)


def get_agent_service_client(config=settings) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=config.AGENT_SERVICE_TIMEOUT)


async def call_agent_service(
    incident_id: str,
    payload: GrafanaWebhook,
    client_factory=get_agent_service_client,
    config=settings,
):
    """
    Calls the external Agent Service for analysis.
    Runs as a background task.
    """
    logger.info("Analyzing incident incident_id=%s", incident_id)
    logger.info(
        "Agent service request config incident_id=%s url=%s timeout=%s payload=%s",
        incident_id,
        config.AGENT_SERVICE_URL,
        config.AGENT_SERVICE_TIMEOUT,
        payload,
    )
    if not config.AGENT_SERVICE_URL:
        logger.info("AGENT_SERVICE_URL not configured; skipping incident_id=%s", incident_id)
        return

    body: dict = payload.model_dump(mode="json")
    if config.AGENT_REMEDIATE_ON_ALERT:
        body["remediate"] = True
        if config.AGENT_REMEDIATION_NAMESPACE:
            body["remediation_namespace"] = config.AGENT_REMEDIATION_NAMESPACE
        else:
            ns = None
            if payload.alerts:
                ns = payload.alerts[0].labels.namespace
            if ns:
                body["remediation_namespace"] = ns

    try:
        async with client_factory(config=config) as client:
            response = await client.post(
                f"{config.AGENT_SERVICE_URL}/webhook/sync",
                json=body,
                headers={"Content-Type": "application/json"},
            )
            response.raise_for_status()

            result = response.json()
            logger.info(
                "Received agent service response incident_id=%s response=%s", incident_id, result
            )

            # Extract data from agent response
            insights = result.get("insights", [])
            actions = result.get("actions", [])
            resolution_summary = result.get("resolution_summary", "")

            # Map the legacy one-shot agent call onto the new incident lifecycle.
            if actions or resolution_summary:
                status = IncidentStatus.RESOLVED
            else:
                status = IncidentStatus.ESCALATED

            # Update incident in database
            update_incident_analysis(
                incident_id=incident_id,
                new_insights=insights,
                new_actions=actions,
                summary=resolution_summary,
                final_status=status,
            )

            logger.info(
                "Updated incident from agent service incident_id=%s status=%s", incident_id, status
            )

    except httpx.TimeoutException:
        logger.warning("Timeout calling agent service incident_id=%s", incident_id)
        update_incident_analysis(
            incident_id=incident_id,
            new_insights=[
                {"type": "error", "key": "Agent Timeout", "value": "Agent service timed out"}
            ],
            new_actions=[],
            summary="Agent service timed out. Manual investigation required.",
            final_status=IncidentStatus.FAILED,
        )
    except httpx.HTTPStatusError as e:
        logger.exception(
            "HTTP error calling agent service incident_id=%s status_code=%s error=%s",
            incident_id,
            e.response.status_code,
            e,
        )
        update_incident_analysis(
            incident_id=incident_id,
            new_insights=[
                {"type": "error", "key": "Agent Error", "value": f"HTTP {e.response.status_code}"}
            ],
            new_actions=[],
            summary=f"Agent service returned error: {e.response.status_code}",
            final_status=IncidentStatus.FAILED,
        )
    except Exception as e:
        logger.exception("Error calling agent service incident_id=%s error=%s", incident_id, e)
        update_incident_analysis(
            incident_id=incident_id,
            new_insights=[{"type": "error", "key": "Agent Error", "value": str(e)}],
            new_actions=[],
            summary=f"Failed to call agent service: {str(e)}",
            final_status=IncidentStatus.FAILED,
        )
