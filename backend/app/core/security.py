import logging
import uuid
from typing import Callable, Literal

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy.orm import Session
from supabase import Client

from app.database.session import get_db
from app.database.supabase import get_admin_supabase
from app.repositories.user_repository import UserRepository

logger = logging.getLogger(__name__)

UserRole = Literal["HR", "Candidate"]
bearer_scheme = HTTPBearer(auto_error=False)


class AuthenticatedUser(BaseModel):
    """Authenticated user profile and role resolved from Supabase Auth + SQLAlchemy."""

    id: str
    email: str
    full_name: str
    role: UserRole


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    client: Client = Depends(get_admin_supabase),
    db: Session = Depends(get_db),
) -> AuthenticatedUser:
    """Verify the Supabase JWT and load the user's profile and role via SQLAlchemy."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        auth_response = client.auth.get_user(credentials.credentials)
    except Exception as exc:
        logger.warning("Supabase JWT verification failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if auth_response is None or auth_response.user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user_uuid = uuid.UUID(str(auth_response.user.id))
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user identifier in authentication token",
        )

    profile = UserRepository.get_by_id(db, user_uuid)
    if profile is None or profile.role not in ("HR", "Candidate"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User profile not found or role is invalid",
        )

    return AuthenticatedUser(
        id=str(profile.id),
        email=profile.email,
        full_name=profile.full_name,
        role=profile.role,  # type: ignore[arg-type]
    )


def require_role(*allowed_roles: UserRole) -> Callable[[AuthenticatedUser], AuthenticatedUser]:
    """Dependency factory enforcing that the authenticated user has an allowed role."""

    def _role_checker(
        current_user: AuthenticatedUser = Depends(get_current_user),
    ) -> AuthenticatedUser:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access restricted to: {', '.join(allowed_roles)}",
            )
        return current_user

    return _role_checker


require_hr = require_role("HR")
require_candidate = require_role("Candidate")
