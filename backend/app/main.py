import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.api.jobs import router as jobs_router
from app.api.resumes import router as resumes_router
from app.core.config import get_settings
from app.database.migrations import run_migrations
from app.database.session import dispose_engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Validate config, run automatic Alembic migrations on startup, and dispose DB pool."""
    missing = []
    if not settings.database_url:
        missing.append("DATABASE_URL")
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

    if settings.auto_run_migrations and settings.sqlalchemy_database_url:
        try:
            run_migrations()
        except Exception as exc:
            logger.exception("Automatic Alembic migration failed on startup: %s", exc)
            raise

    try:
        yield
    finally:
        dispose_engine()


def create_app() -> FastAPI:
    """FastAPI application factory."""
    application = FastAPI(
        title="AI Resume Screener & Auto-Shortlisting API",
        version="0.2.0",
        description="Backend API for AI Resume Screener & Auto-Shortlisting Tool",
        lifespan=lifespan,
    )

    @application.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        """Catch unhandled exceptions and return consistent JSON without leaking stack traces."""
        logger.exception("Unhandled error on %s %s: %s", request.method, request.url.path, exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "An unexpected internal error occurred."},
        )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_url] if settings.frontend_url else ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(jobs_router)
    application.include_router(resumes_router)

    return application


app = create_app()
