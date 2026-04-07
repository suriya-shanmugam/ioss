from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from opentelemetry import trace

from app.auth import get_current_user
from app.models import (
    AuthenticatedUser,
    IncidentDetail,
    IncidentListResponse,
)
from app.repositories.incidents import get_incident_detail, list_incidents
from app.tracing_utils import traced

router = APIRouter(prefix="/incidents", tags=["Incidents"])
tracer = trace.get_tracer(__name__)


@router.get("", response_model=IncidentListResponse)
@traced(
    "list_incident_records",
    attrs={
        "status": ("incident.filter_status", lambda value: value or ""),
        "limit": "incident.limit",
        "next_token": ("incident.has_next_token", bool),
    },
)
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
@traced(
    "get_incident_records_detail",
    attrs={"incident_id": "incident.id"},
    result_attrs=lambda result: {
        "incident.found": True,
        "incident.status": result.status.value,
    },
)
def get_incident_records_detail(
    incident_id: str, current_user: AuthenticatedUser = Depends(get_current_user)
):
    _ = current_user
    span = trace.get_current_span()
    item = get_incident_detail(incident_id)
    if not item:
        span.set_attribute("incident.found", False)
        raise HTTPException(status_code=404, detail="Incident not found")
    return item
