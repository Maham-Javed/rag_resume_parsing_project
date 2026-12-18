from functools import lru_cache
from typing import Optional
from fastapi import HTTPException, status
from supabase import Client, create_client

from app.core.config import get_settings


@lru_cache(maxsize=4)
def _create_cached_client(url: str, key: str) -> Client:
    """Create and cache a Supabase client instance per (url, key) pair."""
    return create_client(url, key)


def get_supabase_client(use_service_role: bool = False) -> Optional[Client]:
    """Return a cached Supabase client using configured URL and API key.

    Returns None if required Supabase credentials are not configured yet.
    """
    settings = get_settings()
    if not settings.supabase_url:
        return None

    key = (
        settings.supabase_service_role_key
        if use_service_role and settings.supabase_service_role_key
        else settings.supabase_anon_key
    )
    if not key:
        return None

    return _create_cached_client(settings.supabase_url, key)


def get_admin_supabase() -> Client:
    """FastAPI dependency returning a service-role Supabase client or raising 500."""
    client = get_supabase_client(use_service_role=True)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Supabase client is not configured",
        )
    return client


def check_supabase_connection() -> dict:
    """Verify Supabase connectivity by running a lightweight PostgreSQL query."""
    settings = get_settings()
    if not settings.supabase_url or not (
        settings.supabase_service_role_key or settings.supabase_anon_key
    ):
        return {
            "connected": False,
            "reason": "SUPABASE_URL or Supabase API key is not configured.",
        }

    try:
        client = get_supabase_client(use_service_role=bool(settings.supabase_service_role_key))
        if client is None:
            return {"connected": False, "reason": "Failed to initialize Supabase client."}
        # Lightweight query against public.users to verify real database reachability
        client.table("users").select("id").limit(1).execute()
        return {"connected": True, "url": settings.supabase_url}
    except Exception as exc:
        return {"connected": False, "reason": str(exc)}
