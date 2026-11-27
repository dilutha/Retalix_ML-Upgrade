from __future__ import annotations

from fastapi import APIRouter

from ..authentication.dependencies import CurrentUser, UserDB
from ..authentication.permissions import permissions_for
from ..core.errors import NotFoundError
from ..database.models import Profile
from ..schemas.platform import MeOut, ProfileUpdate

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.get("/me", response_model=MeOut, summary="The signed-in user, role and permissions")
def me(user: CurrentUser) -> MeOut:
    return MeOut(id=user.user_id, email=user.email, full_name=user.full_name, role=user.role,
                 permissions=permissions_for(user.role))


@router.patch("/me", response_model=MeOut, summary="Update the signed-in user's display name")
def update_me(body: ProfileUpdate, user: CurrentUser, db: UserDB) -> MeOut:
    profile = db.get(Profile, user.user_id)
    if profile is None:
        raise NotFoundError("Profile not found.")
    profile.full_name = body.full_name
    db.flush()
    return MeOut(id=user.user_id, email=user.email, full_name=body.full_name, role=user.role,
                 permissions=permissions_for(user.role))
