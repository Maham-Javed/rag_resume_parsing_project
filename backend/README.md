# AI Resume Screener Backend

FastAPI backend using **SQLAlchemy 2.0**, **Alembic**, **pgvector**, **Supabase Auth/Storage**, and **LangChain + Google Gemini**.

## Quick Setup

1. Create and activate a virtual environment:
   ```bash
   python -m venv venv
   # Windows PowerShell:
   .\venv\Scripts\Activate.ps1
   ```
2. Install dependencies:
   ```bash
   # Production dependencies:
   pip install -r requirements.txt
   # Or include pytest + ruff for development:
   pip install -r requirements-dev.txt
   ```
3. Copy `.env.example` to `.env` and set `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, and `GEMINI_API_KEY`.
4. Start the development server (Alembic migrations run automatically on startup when `AUTO_RUN_MIGRATIONS=true`):
   ```bash
   uvicorn app.main:app --reload --port 8000
   ```
5. Verify health & active Alembic revision at `http://localhost:8000/health`.

## Automation CLI (`manage.py`)

```bash
# Apply all pending migrations (auto-stamps legacy databases from supabase/schema.sql)
python manage.py db migrate

# Check current DB revision vs Alembic head
python manage.py db status

# Autogenerate a new migration after editing app/models/* (auto-linted by ruff hook)
python manage.py db revision -m "describe change"

# Roll back one migration
python manage.py db downgrade

# Preview raw PostgreSQL DDL without connecting to a DB
python manage.py db sql

# Run ruff lint checks and pytest suite
python manage.py check
```

See [docs/README.md](docs/README.md) for the complete modular architecture and file-by-file breakdown.
