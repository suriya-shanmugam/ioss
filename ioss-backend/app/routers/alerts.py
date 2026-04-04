from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from ioss_common.workflow import IncidentStatus

from app.auth import get_current_user
from app.models.schemas import GrafanaWebhook, IncidentDetail, IncidentListResponse
from app.services.agent_workflow_service import enqueue_incident_for_analysis
from app.services.incident_service import get_incident_detail, list_incidents
from app.services.notification_queue_service import enqueue_incident_email_notification

router = APIRouter(prefix="/alerts", tags=["Alerts"])


@router.get("", response_model=IncidentListResponse)
def get_alerts(
    current_user: Dict[str, Any] = Depends(get_current_user),
    status: Optional[str] = Query(
        None,
        description="Filter by status (new/analyzing/executing/verifying/resolved/escalated/failed). Enables sorting.",
    ),
    limit: int = Query(10, le=50),
    next_token: Optional[str] = None,
):
    """
    Get a paginated list of alerts.
    - Provide 'status' to get results sorted by date (Newest First).
    - Returns lightweight summary (no insights/actions).
    """
    try:
        _ = current_user
        result = list_incidents(status=status, limit=limit, next_token=next_token)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{incident_id}", response_model=IncidentDetail)
def get_alert_details(incident_id: str, current_user: Dict[str, Any] = Depends(get_current_user)):
    """
    Get full details for a specific incident.
    Includes insights, actions, and resolution summary.
    """
    _ = current_user
    item = get_incident_detail(incident_id)
    if not item:
        raise HTTPException(status_code=404, detail="Incident not found")
    return item


@router.post("", status_code=202)
async def handle_alert(payload: GrafanaWebhook):
    """
    Receive Grafana webhook alert.
    - Creates incident in database and queues agent analysis work
    - Queues analysis work for an agent via SQS
    - Returns immediately with incident_id
    """
    try:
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
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
