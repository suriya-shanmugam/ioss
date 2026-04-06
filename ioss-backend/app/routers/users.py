from fastapi import APIRouter, Depends, HTTPException

from app.auth import get_current_user
from app.models import AuthenticatedUser, UpdateUserProfileRequest, UserProfile
from app.services.user_service import get_user_profile, upsert_user_profile

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=UserProfile)
def get_my_profile(current_user: AuthenticatedUser = Depends(get_current_user)):
    return get_user_profile(current_user)


@router.put("/me", response_model=UserProfile)
def update_my_profile(
    payload: UpdateUserProfileRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return upsert_user_profile(current_user, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
