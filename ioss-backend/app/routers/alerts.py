from fastapi import APIRouter
from ioss_common.workflow import IncidentStatus

from app.models.schemas import GrafanaWebhook
from app.services.agent_workflow_service import enqueue_incident_for_analysis
from app.services.notification_queue_service import enqueue_incident_email_notification

router = APIRouter(prefix="/alerts", tags=["Alerts"])


@router.post("", status_code=202)
async def handle_alert(payload: GrafanaWebhook):
    """
    Receive Grafana webhook alert.
    - Creates incident in database and queues agent analysis work
    - Queues analysis work for an agent via SQS
    - Returns immediately with incident_id
    """
    incident_id = enqueue_incident_for_analysis(payload)
    if incident_id is None:
        return {
            "message": "Alert ignored",
            "status": "ignored",
        }
    enqueue_incident_email_notification(incident_id)

    return {
        "message": "Alert received",
        "incident_id": incident_id,
        "status": IncidentStatus.ANALYZING.value,
    }
