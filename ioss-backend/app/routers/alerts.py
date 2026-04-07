from fastapi import APIRouter
from ioss_common.workflow import IncidentStatus
from opentelemetry import trace

from app.models import GrafanaWebhook
from app.services.agent_workflow_service import enqueue_incident_for_analysis
from app.services.notification_queue_service import enqueue_incident_email_notification

router = APIRouter(prefix="/alerts", tags=["Alerts"])
tracer = trace.get_tracer(__name__)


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
