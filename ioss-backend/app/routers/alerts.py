from typing import Optional
from fastapi import APIRouter, HTTPException, BackgroundTasks, Query
from app.models.schemas import GrafanaWebhook, IncidentListResponse, IncidentDetail
from app.services.incident_service import (
    create_incident_in_db, 
    list_incidents, 
    get_incident_detail
)
from app.services.analysis_service import call_agent_service

router = APIRouter(
    prefix="/alerts",
    tags=["Alerts"]
)


@router.get("/", response_model=IncidentListResponse)
def get_alerts(
    status: Optional[str] = Query(None, description="Filter by status (inprogress/resolved/analyzed/error). Enables sorting."),
    limit: int = Query(10, le=50),
    next_token: Optional[str] = None
):
    """
    Get a paginated list of alerts.
    - Provide 'status' to get results sorted by date (Newest First).
    - Returns lightweight summary (no insights/actions).
    """
    try:
        result = list_incidents(status=status, limit=limit, next_token=next_token)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{incident_id}", response_model=IncidentDetail)
def get_alert_details(incident_id: str):
    """
    Get full details for a specific incident.
    Includes insights, actions, and resolution summary.
    """
    item = get_incident_detail(incident_id)
    if not item:
        raise HTTPException(status_code=404, detail="Incident not found")
    return item


@router.post("/", status_code=202)
async def handle_alert(payload: GrafanaWebhook, background_tasks: BackgroundTasks):
    """
    Receive Grafana webhook alert.
    - Creates incident in database with status 'inprogress'
    - Triggers background task to call Agent Service for analysis
    - Returns immediately with incident_id
    """
    try:
        incident_id = create_incident_in_db(payload)
        
        # Call agent service in background with full payload
        background_tasks.add_task(
            call_agent_service, 
            incident_id, 
            payload
        )
        
        return {
            "message": "Alert received",
            "incident_id": incident_id,
            "status": "inprogress"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
