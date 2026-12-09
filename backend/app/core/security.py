import logging
from typing import Callable, Literal
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.database.supabase import get_supabase_client

logger = logging.getLogger(__name__)

UserRole = Literal["HR", "Candidate"]
bearer_scheme = HTTPBearer(auto_error=False)


class AuthenticatedUser(BaseModel):
    """Authenticated user profile and role resolved from Supabase Auth + Users table."""

    id: str
    email: str
    full_name: str
    role: UserRole


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedUser:
    """Verify the Supabase JWT and load the user's profile and role from public.users."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Use service-role client on the backend so we can query public.users reliably;
    # authorization and ownership are strictly enforced in FastAPI dependencies below.
    client = get_supabase_client(use_service_role=True)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Supabase client is not configured",
        )

    # Verify the JWT directly against Supabase Auth (supports both legacy HS256 and ECC/JWKS keys)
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

    user_id = str(auth_response.user.id)

    try:
        profile_resp = (
            client.table("users")
            .select("id, email, full_name, role")
            .eq("id", user_id)
            .single()
            .execute()
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User profile not found",
        )

    profile = profile_resp.data
    if not profile or profile.get("role") not in ("HR", "Candidate"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User profile or role is invalid",
        )

    return AuthenticatedUser(
        id=str(profile["id"]),
        email=str(profile["email"]),
        full_name=str(profile["full_name"]),
        role=profile["role"],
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
