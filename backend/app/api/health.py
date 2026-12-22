from fastapi import APIRouter

from app.database.session import check_database_connection
from app.database.supabase import check_supabase_connection

router = APIRouter(tags=["Health"])


@router.get("/health")
def health_check() -> dict:
    """Return service health, SQLAlchemy/Alembic DB status, and Supabase Auth/Storage status."""
    database_status = check_database_connection()
    supabase_status = check_supabase_connection()
    overall = "ok" if database_status.get("connected") else "degraded"
    return {
        "status": overall,
        "database": database_status,
        "supabase": supabase_status,
    }
