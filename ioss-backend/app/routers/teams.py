from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import get_current_user
from app.models import (
    AuthenticatedUser,
    CreateTeamRequest,
    TeamAlertOwnershipResponse,
    TeamDetail,
    TeamListResponse,
    TeamMemberSummary,
    UpdateTeamNotificationsRequest,
    UpdateTeamOnCallRequest,
)
from app.services.alert_catalog_service import (
    claim_team_alert,
    list_team_alerts,
    unclaim_team_alert,
)
from app.services.team_service import (
    create_team,
    delete_team,
    get_team_detail,
    join_team,
    leave_team,
    list_teams,
    update_team_notifications,
    update_team_on_call,
)

router = APIRouter(prefix="/teams", tags=["Teams"])


@router.get("", response_model=TeamListResponse)
def get_teams(
    search: str | None = Query(default=None),
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    return list_teams(current_user, search=search)


@router.post("", response_model=TeamDetail, status_code=201)
def create_team_endpoint(
    payload: CreateTeamRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return create_team(current_user, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{team_id}", response_model=TeamDetail)
def get_team(team_id: str, current_user: AuthenticatedUser = Depends(get_current_user)):
    try:
        return get_team_detail(team_id, current_user)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{team_id}/members", response_model=list[TeamMemberSummary])
def get_team_members(team_id: str, current_user: AuthenticatedUser = Depends(get_current_user)):
    try:
        return get_team_detail(team_id, current_user).members
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{team_id}/alerts", response_model=TeamAlertOwnershipResponse)
def get_team_alerts(team_id: str, current_user: AuthenticatedUser = Depends(get_current_user)):
    try:
        return list_team_alerts(team_id, current_user)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{team_id}/join", response_model=TeamDetail)
def join_team_endpoint(team_id: str, current_user: AuthenticatedUser = Depends(get_current_user)):
    try:
        return join_team(team_id, current_user)
    except ValueError as exc:
        status_code = 404 if str(exc) == "Team not found" else 400
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc


@router.delete("/{team_id}", status_code=204)
def delete_team_endpoint(team_id: str, current_user: AuthenticatedUser = Depends(get_current_user)):
    try:
        delete_team(team_id, current_user)
    except ValueError as exc:
        if str(exc) == "Team not found":
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.post("/{team_id}/leave", status_code=204)
def leave_team_endpoint(team_id: str, current_user: AuthenticatedUser = Depends(get_current_user)):
    try:
        leave_team(team_id, current_user)
    except ValueError as exc:
        if str(exc) == "Team not found":
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.put("/{team_id}/on-call", response_model=TeamDetail)
def update_team_on_call_endpoint(
    team_id: str,
    payload: UpdateTeamOnCallRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return update_team_on_call(team_id, current_user, payload)
    except ValueError as exc:
        if str(exc) == "Team not found":
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.put("/{team_id}/notifications", response_model=TeamDetail)
def update_team_notifications_endpoint(
    team_id: str,
    payload: UpdateTeamNotificationsRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return update_team_notifications(team_id, current_user, payload)
    except ValueError as exc:
        if str(exc) == "Team not found":
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.put("/{team_id}/alerts/{alert_key:path}", response_model=TeamAlertOwnershipResponse)
def claim_team_alert_endpoint(
    team_id: str,
    alert_key: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return claim_team_alert(team_id, alert_key, current_user)
    except ValueError as exc:
        if str(exc) in {"Team not found", "Alert not found"}:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.delete("/{team_id}/alerts/{alert_key:path}", response_model=TeamAlertOwnershipResponse)
def unclaim_team_alert_endpoint(
    team_id: str,
    alert_key: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return unclaim_team_alert(team_id, alert_key, current_user)
    except ValueError as exc:
        if str(exc) in {"Team not found", "Alert not found"}:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        raise HTTPException(status_code=403, detail=str(exc)) from exc
