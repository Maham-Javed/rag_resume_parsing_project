import logging
from contextlib import asynccontextmanager
from typing import Literal
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from supabase import Client

from app.api.jobs import router as jobs_router
from app.api.resumes import router as resumes_router
from app.core.config import get_settings
from app.core.security import AuthenticatedUser, get_current_user
from app.database.supabase import check_supabase_connection, get_admin_supabase

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Validate required environment variables on application startup."""
    missing = []
    if not settings.supabase_url:
        missing.append("SUPABASE_URL")
    if not settings.supabase_service_role_key:
        missing.append("SUPABASE_SERVICE_ROLE_KEY")
    if not settings.gemini_api_key:
        missing.append("GEMINI_API_KEY")
    if missing:
        logger.warning("Missing required environment variables: %s", ", ".join(missing))
    else:
        logger.info("Environment configuration validated successfully.")
    yield


app = FastAPI(
    title="AI Resume Screener & Auto-Shortlisting API",
    version="0.1.0",
    description="Backend API for AI Resume Screener & Auto-Shortlisting Tool",
    lifespan=lifespan,
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch unhandled exceptions and return consistent JSON without leaking stack traces."""
    logger.exception("Unhandled error on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected internal error occurred."},
    )

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url] if settings.frontend_url else ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(jobs_router)
app.include_router(resumes_router)


@app.get("/health", tags=["Health"])
def health_check() -> dict:
    """Return service health and Supabase connection status."""
    supabase_status = check_supabase_connection()
    return {
        "status": "ok",
        "supabase": supabase_status,
    }


class SignUpRequest(BaseModel):
    """Payload for creating a new user account without email confirmation."""

    email: str = Field(..., min_length=5)
    password: str = Field(..., min_length=6)
    full_name: str = Field(..., min_length=1, max_length=120)
    role: Literal["HR", "Candidate"] = "Candidate"


@app.post("/api/auth/signup", status_code=status.HTTP_201_CREATED, tags=["Auth"])
def sign_up(
    payload: SignUpRequest,
    client: Client = Depends(get_admin_supabase),
) -> dict:
    """Create a confirmed Supabase Auth user with unique email and role metadata."""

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

    return {"id": str(response.user.id), "email": response.user.email}


@app.get("/api/auth/me", response_model=AuthenticatedUser, tags=["Auth"])
def get_me(current_user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
    """Return the authenticated user's profile and role."""
    return current_user
