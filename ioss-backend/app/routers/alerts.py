import logging

from fastapi import APIRouter, Depends, HTTPException
from ioss_common.workflow import IncidentStatus
from opentelemetry import trace

from app.auth import get_current_user
from app.models import (
    AlertCatalogSyncResponse,
    AuthenticatedUser,
    GrafanaAlertCatalogResponse,
    GrafanaWebhook,
)
from app.services.agent_workflow_service import enqueue_incident_for_analysis
from app.services.alert_catalog_service import (
    list_alert_catalog,
    list_unowned_alerts,
    sync_grafana_alert_catalog,
)
from app.services.notification_queue_service import enqueue_incident_email_notification

router = APIRouter(prefix="/alerts", tags=["Alerts"])
tracer = trace.get_tracer(__name__)
logger = logging.getLogger(__name__)


@router.get("/catalog", response_model=GrafanaAlertCatalogResponse)
def get_alert_catalog(current_user: AuthenticatedUser = Depends(get_current_user)):
    return list_alert_catalog(current_user)


@router.get("/unowned", response_model=GrafanaAlertCatalogResponse)
def get_unowned_alerts(current_user: AuthenticatedUser = Depends(get_current_user)):
    return list_unowned_alerts(current_user)


@router.post("/catalog/sync", response_model=AlertCatalogSyncResponse)
def sync_alert_catalog(current_user: AuthenticatedUser = Depends(get_current_user)):
    try:
        return sync_grafana_alert_catalog(current_user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("", status_code=202)
async def handle_alert(payload: GrafanaWebhook):
    """
    Receive Grafana webhook alert.
    - Creates incident in database and queues agent analysis work
    - Queues analysis work for an agent via SQS
    - Returns immediately with incident_id
    """
    with tracer.start_as_current_span(
        "handle_alert",
        attributes={
            "grafana.receiver": payload.receiver,
            "grafana.status": payload.status,
            "grafana.alert_count": len(payload.alerts),
        },
    ) as span:
        logger.info("Received Grafana alert webhook payload=%s", payload.model_dump(mode="json"))
        incident_id = enqueue_incident_for_analysis(payload)
        if incident_id is None:
            span.set_attribute("incident.ignored", True)
            return {
                "message": "Alert ignored",
                "status": "ignored",
            }
        span.set_attribute("incident.id", incident_id)
        enqueue_incident_email_notification(incident_id)

        return {
            "message": "Alert received",
            "incident_id": incident_id,
            "status": IncidentStatus.ANALYZING.value,
        }
