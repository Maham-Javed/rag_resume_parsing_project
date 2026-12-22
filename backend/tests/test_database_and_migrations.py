from io import StringIO
from types import SimpleNamespace

from alembic import command
from alembic.script import ScriptDirectory

from app.core.config import Settings
from app.database import migrations as migrations_mod
from app.database.migrations import INITIAL_REVISION, get_alembic_config
from app.models import Base, Job, Resume, Score, User


def test_settings_normalizes_database_url_and_detects_pooler():
    direct = Settings(
        database_url="postgres://postgres:secret@db.example.supabase.co:5432/postgres"
    )
    assert (
        direct.sqlalchemy_database_url
        == "postgresql+psycopg://postgres:secret@db.example.supabase.co:5432/postgres"
    )
    assert direct.is_transaction_pooler is False

    pooler = Settings(
        database_url="postgresql://postgres.ref:secret@aws-0-us-east-1.pooler.supabase.com:6543/postgres"
    )
    assert pooler.sqlalchemy_database_url.startswith("postgresql+psycopg://")
    assert pooler.is_transaction_pooler is True


def test_orm_metadata_matches_core_tables_and_indexes():
    assert set(Base.metadata.tables.keys()) == {"users", "jobs", "resumes", "scores"}

    assert User.__tablename__ == "users"
    assert Job.__tablename__ == "jobs"
    assert Resume.__tablename__ == "resumes"
    assert Score.__tablename__ == "scores"

    job_index_names = {idx.name for idx in Job.__table__.indexes}
    assert {"idx_jobs_created_by", "idx_jobs_is_active", "idx_jobs_embedding_hnsw"}.issubset(
        job_index_names
    )

    resume_index_names = {idx.name for idx in Resume.__table__.indexes}
    assert {
        "idx_resumes_candidate_id",
        "idx_resumes_status",
        "idx_resumes_embedding_hnsw",
    }.issubset(resume_index_names)

    score_constraints = {c.name for c in Score.__table__.constraints}
    assert "unique_resume_job" in score_constraints


def test_alembic_has_single_head_and_valid_offline_sql():
    cfg = get_alembic_config(
        database_url="postgresql+psycopg://postgres:postgres@localhost:5432/postgres"
    )
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1
    assert heads[0] == INITIAL_REVISION

    # Verify upgrade DDL renders cleanly in offline PostgreSQL mode
    upgrade_buf = StringIO()
    cfg.output_buffer = upgrade_buf
    command.upgrade(cfg, "head", sql=True)
    upgrade_sql = upgrade_buf.getvalue()

    assert "CREATE EXTENSION IF NOT EXISTS vector" in upgrade_sql
    assert "CREATE TABLE users" in upgrade_sql
    assert "CREATE TABLE jobs" in upgrade_sql
    assert "CREATE TABLE resumes" in upgrade_sql
    assert "CREATE TABLE scores" in upgrade_sql
    assert "idx_jobs_embedding_hnsw" in upgrade_sql
    assert "match_jobs_for_resume" in upgrade_sql
    assert "handle_new_user" in upgrade_sql

    # Verify downgrade DDL renders cleanly back to base
    downgrade_buf = StringIO()
    cfg.output_buffer = downgrade_buf
    command.downgrade(cfg, f"{INITIAL_REVISION}:base", sql=True)
    downgrade_sql = downgrade_buf.getvalue()

    assert "DROP TABLE scores" in downgrade_sql
    assert "DROP TABLE resumes" in downgrade_sql
    assert "DROP TABLE jobs" in downgrade_sql
    assert "DROP TABLE users" in downgrade_sql


def test_auto_stamp_detects_preexisting_schema(monkeypatch):
    stamped_revisions: list[str] = []

    monkeypatch.setattr(
        migrations_mod,
        "inspect",
        lambda _conn: SimpleNamespace(
            get_table_names=lambda schema="public": ["users", "jobs", "resumes", "scores"]
        ),
    )
    monkeypatch.setattr(
        migrations_mod.command,
        "stamp",
        lambda _cfg, rev: stamped_revisions.append(rev),
    )

    cfg = get_alembic_config(
        database_url="postgresql+psycopg://postgres:postgres@localhost:5432/postgres"
    )
    assert migrations_mod._auto_stamp_if_preexisting_schema(cfg, object()) is True
    assert stamped_revisions == [INITIAL_REVISION]

    # When alembic_version already exists, auto-stamp should do nothing
    stamped_revisions.clear()
    monkeypatch.setattr(
        migrations_mod,
        "inspect",
        lambda _conn: SimpleNamespace(
            get_table_names=lambda schema="public": [
                "alembic_version",
                "users",
                "jobs",
                "resumes",
                "scores",
            ]
        ),
    )
    assert migrations_mod._auto_stamp_if_preexisting_schema(cfg, object()) is False
    assert stamped_revisions == []

