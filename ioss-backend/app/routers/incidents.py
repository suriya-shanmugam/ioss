from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import get_current_user
from app.models import (
    AuthenticatedUser,
    IncidentDetail,
    IncidentListResponse,
)
from app.repositories.incidents import get_incident_detail, list_incidents

router = APIRouter(prefix="/incidents", tags=["Incidents"])


@router.get("", response_model=IncidentListResponse)
def list_incident_records(
    current_user: AuthenticatedUser = Depends(get_current_user),
    status: Optional[str] = Query(
        None,
        description="Filter by status (new/analyzing/executing/verifying/resolved/escalated/failed). Enables sorting.",
    ),
    limit: int = Query(10, le=50),
    next_token: Optional[str] = None,
):
    try:
        _ = current_user
        return list_incidents(status=status, limit=limit, next_token=next_token)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/{incident_id}", response_model=IncidentDetail)
def get_incident_records_detail(
    incident_id: str, current_user: AuthenticatedUser = Depends(get_current_user)
):
    _ = current_user
    item = get_incident_detail(incident_id)
    if not item:
        raise HTTPException(status_code=404, detail="Incident not found")
    return item
