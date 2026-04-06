import logging

from fastapi import APIRouter, Depends, HTTPException

from app.auth import get_current_user
from app.models import AuthenticatedUser
from app.services.seed_service import clear_incident_data, seed_incidents

router = APIRouter(prefix="/seed", tags=["Seed"])
logger = logging.getLogger(__name__)


@router.post("/incidents")
def seed_incident_data(current_user: AuthenticatedUser = Depends(get_current_user)):
    try:
        _ = current_user
        return seed_incidents(count=5)
    except Exception as exc:
        logger.exception("Failed to seed incidents")
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.delete("/incidents")
def clear_seeded_incident_data(current_user: AuthenticatedUser = Depends(get_current_user)):
    try:
        _ = current_user
        return clear_incident_data()
    except Exception as exc:
        logger.exception("Failed to clear incident data")
        raise HTTPException(status_code=500, detail=str(exc)) from exc
