"""Backend automation CLI for Alembic database migrations and quality checks.

Usage:
    python manage.py db migrate
    python manage.py db revision -m "add candidate notes"
    python manage.py db status
    python manage.py db downgrade [-r -1]
    python manage.py db sql
    python manage.py check
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from alembic import command

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.migrations import (  # noqa: E402
    create_revision,
    downgrade_migration,
    get_alembic_config,
    get_migration_status,
    run_migrations,
)


def _cmd_db_migrate(_args: argparse.Namespace) -> int:
    result = run_migrations()
    print(json.dumps(result, indent=2))
    return 0 if result.get("ran") else 1


def _cmd_db_status(_args: argparse.Namespace) -> int:
    status = get_migration_status()
    print(json.dumps(status, indent=2))
    return 0 if status.get("is_up_to_date") else 2


def _cmd_db_revision(args: argparse.Namespace) -> int:
    create_revision(message=args.message, autogenerate=not args.empty)
    return 0


def _cmd_db_downgrade(args: argparse.Namespace) -> int:
    downgrade_migration(revision=args.revision)
    print(f"Downgraded database to revision: {args.revision}")
    return 0


def _cmd_db_sql(args: argparse.Namespace) -> int:
    cfg = get_alembic_config(
        database_url="postgresql+psycopg://user:pass@localhost:5432/postgres"
    )
    command.upgrade(cfg, args.revision, sql=True)
    return 0


def _cmd_check(_args: argparse.Namespace) -> int:
    python_exe = sys.executable
    ruff_cmd = [python_exe, "-m", "ruff", "check", "app", "alembic", "tests", "manage.py"]
    pytest_cmd = [python_exe, "-m", "pytest", "-q"]

    print("Running ruff lint checks...")
    ruff_res = subprocess.run(ruff_cmd, cwd=BACKEND_DIR, check=False)
    if ruff_res.returncode != 0:
        return ruff_res.returncode

    print("Running pytest suite...")
    pytest_res = subprocess.run(pytest_cmd, cwd=BACKEND_DIR, check=False)
    return pytest_res.returncode


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="AI Resume Screener backend CLI")
    subparsers = parser.add_subparsers(dest="group", required=True)

    # db command group
    db_parser = subparsers.add_parser("db", help="Database & Alembic migration commands")
    db_sub = db_parser.add_subparsers(dest="action", required=True)

    p_migrate = db_sub.add_parser("migrate", help="Apply all pending migrations (with auto-stamp)")
    p_migrate.set_defaults(func=_cmd_db_migrate)

    p_status = db_sub.add_parser("status", help="Show current vs head Alembic revision")
    p_status.set_defaults(func=_cmd_db_status)

    p_rev = db_sub.add_parser("revision", help="Create a new Alembic migration")
    p_rev.add_argument("-m", "--message", required=True, help="Short migration description")
    p_rev.add_argument(
        "--empty",
        action="store_true",
        help="Create an empty revision instead of autogenerating from ORM models",
    )
    p_rev.set_defaults(func=_cmd_db_revision)

    p_down = db_sub.add_parser("downgrade", help="Roll back migrations")
    p_down.add_argument("-r", "--revision", default="-1", help="Target revision (default: -1)")
    p_down.set_defaults(func=_cmd_db_downgrade)

    p_sql = db_sub.add_parser("sql", help="Render offline PostgreSQL DDL for migrations")
    p_sql.add_argument("-r", "--revision", default="head", help="Target revision (default: head)")
    p_sql.set_defaults(func=_cmd_db_sql)

    # quality check command
    p_check = subparsers.add_parser("check", help="Run ruff lint and pytest test suite")
    p_check.set_defaults(func=_cmd_check)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
