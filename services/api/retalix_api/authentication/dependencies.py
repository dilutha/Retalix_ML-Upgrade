"""FastAPI dependencies: current principal, role checks and RLS-scoped database sessions."""
from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import Settings, get_settings
from ..core.errors import ForbiddenError, UnauthorizedError
from ..core.logging import user_id_var
from ..database import session as db
from ..database.models import Profile, UserRole
from .jwt import TokenVerifier

ROLES = ("admin", "planner", "analyst", "viewer")
bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    email: str
    full_name: str | None
    role: str
    claims: dict[str, Any]

    def has_role(self, *roles: str) -> bool:
        return self.role in roles


def get_verifier(settings: Annotated[Settings, Depends(get_settings)]) -> TokenVerifier:
    return TokenVerifier(settings)


def get_service_db() -> Iterator[Session]:
    session = db.new_service_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    verifier: Annotated[TokenVerifier, Depends(get_verifier)],
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Sign in to continue.")
    token = verifier.verify(credentials.credentials)
    with db.service_session() as session:
        row = session.execute(
            select(Profile.email, Profile.full_name, Profile.is_active, UserRole.role)
            .join(UserRole, UserRole.user_id == Profile.id, isouter=True)
            .where(Profile.id == token.user_id)
        ).first()
    if row is None:
        raise ForbiddenError("Your account has no Retalix profile. Ask an administrator for access.")
    if not row.is_active:
        raise ForbiddenError("Your account has been deactivated.")
    if row.role is None:
        raise ForbiddenError("Your account has no role assigned.")
    user_id_var.set(str(token.user_id))
    request.state.user_id = str(token.user_id)
    return Principal(token.user_id, row.email, row.full_name, row.role, token.claims)


CurrentUser = Annotated[Principal, Depends(get_principal)]


def require_roles(*roles: str):
    unknown = set(roles) - set(ROLES)
    if unknown:
        raise ValueError(f"unknown roles {unknown}")

    def dependency(principal: CurrentUser) -> Principal:
        if not principal.has_role(*roles):
            raise ForbiddenError("You do not have permission to perform this action.")
        return principal

    return dependency


def get_user_db(principal: CurrentUser) -> Iterator[Session]:
    """Session whose every transaction runs as `authenticated` with the caller's claims (RLS enforced)."""
    session = db.new_user_session(principal.claims)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


UserDB = Annotated[Session, Depends(get_user_db)]
ServiceDB = Annotated[Session, Depends(get_service_db)]
AnyActiveUser = CurrentUser
Planner = Annotated[Principal, Depends(require_roles("admin", "planner"))]
Analyst = Annotated[Principal, Depends(require_roles("admin", "analyst", "planner"))]
Admin = Annotated[Principal, Depends(require_roles("admin"))]
