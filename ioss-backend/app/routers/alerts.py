from typing import Any, Dict, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query

from app.auth import get_current_user
from app.models.schemas import GrafanaWebhook, IncidentDetail, IncidentListResponse, IncidentStatus
from app.services.analysis_service import call_agent_service
from app.services.incident_service import create_incident_in_db, get_incident_detail, list_incidents
from app.services.notification_queue_service import enqueue_incident_email_notification

router = APIRouter(prefix="/alerts", tags=["Alerts"])


@router.get("", response_model=IncidentListResponse)
def get_alerts(
    current_user: Dict[str, Any] = Depends(get_current_user),
    status: Optional[str] = Query(
        None, description="Filter by status (inprogress/resolved/analyzed/error). Enables sorting."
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
async def handle_alert(payload: GrafanaWebhook, background_tasks: BackgroundTasks):
    """
    Receive Grafana webhook alert.
    - Creates incident in database with status 'new'
    - Triggers background task to call Agent Service for analysis
    - Returns immediately with incident_id
    """
    try:
        incident_id = create_incident_in_db(payload)
        enqueue_incident_email_notification(incident_id)

        # Call agent service in background with full payload
        background_tasks.add_task(call_agent_service, incident_id, payload)

        return {
            "message": "Alert received",
            "incident_id": incident_id,
            "status": IncidentStatus.NEW.value,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
