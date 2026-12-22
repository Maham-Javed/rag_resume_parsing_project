from fastapi import APIRouter, Depends, HTTPException, status
from supabase import Client

from app.core.security import AuthenticatedUser, get_current_user
from app.database.supabase import get_admin_supabase
from app.schemas.auth import SignUpRequest, SignUpResponse

router = APIRouter(prefix="/api/auth", tags=["Auth"])


@router.post("/signup", response_model=SignUpResponse, status_code=status.HTTP_201_CREATED)
def sign_up(
    payload: SignUpRequest,
    client: Client = Depends(get_admin_supabase),
) -> SignUpResponse:
    """Create a confirmed Supabase Auth user with role metadata (trigger syncs public.users)."""
    try:
        response = client.auth.admin.create_user(
            {
                "email": payload.email.strip().lower(),
                "password": payload.password,
                "email_confirm": True,
                "user_metadata": {
                    "full_name": payload.full_name.strip(),
                    "role": payload.role,
                },
            }
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    if response is None or response.user is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unable to create user account",
        )

    return SignUpResponse(id=str(response.user.id), email=response.user.email or payload.email)


@router.get("/me", response_model=AuthenticatedUser)
def get_me(current_user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
    """Return the authenticated user's profile and role."""
    return current_user
