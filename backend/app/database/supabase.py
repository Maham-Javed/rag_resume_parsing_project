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
    """Return a cached Supabase client for Auth and Storage operations."""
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
    """FastAPI dependency returning a service-role Supabase client (Auth/Storage)."""
    client = get_supabase_client(use_service_role=True)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Supabase client is not configured",
        )
    return client


def check_supabase_connection() -> dict:
    """Verify Supabase Auth/Storage client configuration and reachability."""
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
        client.storage.list_buckets()
        return {"connected": True, "url": settings.supabase_url}
    except Exception as exc:
        return {"connected": False, "reason": str(exc)}
