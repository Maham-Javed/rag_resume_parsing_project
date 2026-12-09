from typing import Optional
from supabase import Client, create_client

from app.core.config import get_settings


def get_supabase_client(use_service_role: bool = False) -> Optional[Client]:
    """Create a Supabase client using configured URL and API key.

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

    return create_client(settings.supabase_url, key)


def check_supabase_connection() -> dict:
    """Verify that the Supabase client can be initialized and reach the Auth service."""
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
        # Lightweight check against Supabase Auth settings endpoint via client
        client.auth.get_session()
        return {"connected": True, "url": settings.supabase_url}
    except Exception as exc:
        return {"connected": False, "reason": str(exc)}
