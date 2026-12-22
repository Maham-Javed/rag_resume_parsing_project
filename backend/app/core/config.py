from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # PostgreSQL / SQLAlchemy (Supabase direct or pooler connection string)
    database_url: str = ""
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_recycle: int = 1800
    db_echo: bool = False
    auto_run_migrations: bool = True

    # Supabase Platform (Auth & Storage)
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""

    # AI & Frontend
    gemini_api_key: str = ""
    frontend_url: str = "http://localhost:5173"

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def sqlalchemy_database_url(self) -> str:
        """Return a SQLAlchemy-ready PostgreSQL URL using the psycopg v3 driver."""
        url = self.database_url.strip()
        if not url:
            return ""
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://") :]
        return url

    @property
    def is_transaction_pooler(self) -> bool:
        """Detect Supabase PgBouncer transaction pooler (port 6543 or pooler host)."""
        if not self.database_url:
            return False
        parsed = urlparse(self.database_url)
        return parsed.port == 6543 or (parsed.hostname or "").endswith("pooler.supabase.com")


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
