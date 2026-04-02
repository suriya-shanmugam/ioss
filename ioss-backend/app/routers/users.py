from typing import Any, Dict

from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.models.schemas import UpdateUserProfileRequest, UserProfile
from app.services.user_service import get_user_profile, upsert_user_profile

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=UserProfile)
def get_my_profile(current_user: Dict[str, Any] = Depends(get_current_user)):
    return get_user_profile(current_user)


@router.put("/me", response_model=UserProfile)
def update_my_profile(
    payload: UpdateUserProfileRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    return upsert_user_profile(current_user, payload)
