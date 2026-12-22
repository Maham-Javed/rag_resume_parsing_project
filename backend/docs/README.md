# Backend (FastAPI + SQLAlchemy 2.0 + Alembic + LangChain) Documentation

## 1. Architectural Overview

The `backend/` service is the **API, authentication, PostgreSQL/pgvector persistence, schema migration, and AI evaluation layer** for the AI Resume Screener platform. It follows a strict modular, layered architecture so HTTP handling, security, persistence, external integrations, and background tasks remain cleanly decoupled.

### Architectural Layers

| Layer | Folder / Files | Responsibility |
|---|---|---|
| **Application Entry & Lifecycle** | `app/main.py` | FastAPI application factory (`create_app()`), CORS middleware, global exception handler, startup environment validation, automatic Alembic migration execution, and graceful DB pool disposal on shutdown. |
| **HTTP API Layer** | `app/api/health.py`, `auth.py`, `jobs.py`, `resumes.py` | Thin FastAPI routers handling request/path validation (including UUID validation), RBAC/ownership checks, delegating to repositories and services, scheduling background tasks, and serializing Pydantic responses. |
| **Core Configuration & Security** | `app/core/config.py`, `security.py` | Typed environment configuration (`pydantic-settings`), PostgreSQL URL normalization (`psycopg` v3), Supabase Transaction Pooler detection, Bearer JWT verification against Supabase Auth, and `require_hr` / `require_candidate` guards. |
| **Schemas** | `app/schemas/auth.py`, `job.py`, `resume.py`, `score.py` | Pydantic request/response contracts and structured Gemini output schemas (`ParsedResume`, `CandidateEvaluation`). |
| **Services** | `app/services/storage_service.py`, `pdf_service.py`, `embedding_service.py`, `gemini_service.py`, `matching_service.py` | External integrations and domain utilities: private Supabase Storage PDF I/O, PyMuPDF text extraction, 768-dim Gemini embeddings, LangChain + Gemini structured LLM chains with automatic model fallback, and active-job vector matching. |
| **Background Tasks** | `app/tasks/resume_processing.py` | Asynchronous processing pipelines (`process_resume_task`, `evaluate_job_against_existing_resumes`) using bounded concurrency (`ThreadPoolExecutor(max_workers=3)`) and short, thread-isolated DB transactions. |
| **Repositories** | `app/repositories/user_repository.py`, `job_repository.py`, `resume_repository.py`, `score_repository.py` | Exclusive data access layer containing all SQLAlchemy 2.0 queries, eager joins (`joinedload`), native `pgvector` cosine distance searches, and idempotent PostgreSQL `ON CONFLICT` upserts. |
| **ORM Models** | `app/models/user.py`, `job.py`, `resume.py`, `score.py` | Declarative SQLAlchemy 2.0 table definitions (`User`, `Job`, `Resume`, `Score`) with `pgvector.sqlalchemy.Vector(768)` columns, constraints, and B-tree/HNSW indexes. |
| **Database & Migrations** | `app/database/base.py`, `session.py`, `migrations.py`, `supabase.py`, `alembic/` | Connection-pooled SQLAlchemy engine, `get_db()` request dependency, `session_scope()` background context manager, automated Alembic runner (`pg_advisory_lock` + legacy auto-stamp), and cached Supabase Auth/Storage client. |
| **Automation & Tests** | `manage.py`, `tests/` | CLI for migrations and quality checks (`db migrate/status/revision/downgrade/sql`, `check`) plus automated `pytest` and `ruff` verification. |

### Persistence Boundary
- **PostgreSQL (`public.*`)** is accessed exclusively through **SQLAlchemy 2.0** (`psycopg` v3 + `pgvector`), with all schema changes versioned and automated via **Alembic**.
- **Supabase Python SDK** (`app/database/supabase.py`, `app/services/storage_service.py`) is scoped strictly to **Supabase Auth** (JWT verification and admin user creation) and **Supabase Storage** (private `resumes` PDF bucket).

---

## 2. Startup & Automated Migration Lifecycle

When Uvicorn boots `app.main:app`, FastAPI's `lifespan` manages the full startup and shutdown sequence automatically:

1. **Configuration Loading & Validation (`app/core/config.py`, `app/main.py`)**:
   - Loads environment variables from `backend/.env` and verifies `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and `GEMINI_API_KEY`.
   - Normalizes `postgres://` and `postgresql://` URIs to `postgresql+psycopg://` automatically.
   - Detects Supabase PgBouncer Transaction Pooler connections (`port 6543` or `*.pooler.supabase.com`) and disables `psycopg` server-side prepared statements (`prepare_threshold=None`) to avoid prepared-statement collisions.
2. **Automated Schema Migration (`app/database/migrations.py`, `alembic/`)**:
   - When `AUTO_RUN_MIGRATIONS=true` (default) and `DATABASE_URL` is configured, `run_migrations()` acquires a PostgreSQL session advisory lock (`pg_advisory_lock`) so concurrent worker startups never race.
   - **Legacy Schema Auto-Stamping**: If the database already contains `users`, `jobs`, `resumes`, and `scores` (from an earlier manual `supabase/schema.sql` run) without an `alembic_version` table, the runner automatically stamps `0001_initial_schema` before applying subsequent revisions.
   - Executes `alembic upgrade head`, releases the advisory lock, and begins serving traffic.
3. **Graceful Shutdown (`app/database/session.py`)**:
   - On server exit, `lifespan` executes `dispose_engine()` to cleanly close pooled PostgreSQL connections.

---

## 3. End-to-End Request / Response Flows

### Flow A: Authentication & Role Resolution
1. **Account Creation (`POST /api/auth/signup`)**:
   - The frontend (`frontend/src/pages/Login.tsx` → `AuthContext.tsx` → `services/api.ts`) submits `email`, `password`, `full_name`, and `role` (`HR` or `Candidate`).
   - `app/api/auth.py` validates the payload against `SignUpRequest` (`app/schemas/auth.py`) and calls Supabase Auth Admin (`create_user` with `email_confirm=True` and user metadata).
   - The database trigger `handle_new_user()` on `auth.users` (provisioned by `0001_initial_schema.py`) automatically inserts the matching row into `public.users`.
   - Returns `201 Created` (`SignUpResponse`).
2. **Sign-In & Profile Resolution (`GET /api/auth/me`)**:
   - The frontend signs in directly via `@supabase/supabase-js` (`signInWithPassword`) to obtain a JWT `access_token`.
   - `frontend/src/services/api.ts` (`authorizedFetch`) attaches `Authorization: Bearer <token>` on every protected call and automatically refreshes the session once on `401`.
   - `app/core/security.py` (`get_current_user`) verifies the JWT against Supabase Auth, extracts the user UUID, and loads the profile and `role` from `public.users` via `UserRepository.get_by_id()` (`app/repositories/user_repository.py`).
   - Returns `200 OK` (`AuthenticatedUser`), enabling role-based routing to `/hr` or `/candidate`.

### Flow B: HR Job Creation, Updates & Automatic Candidate Re-Scoring
1. **Job Creation (`POST /api/jobs`)**:
   - `frontend/src/pages/CreateJob.tsx` submits `title`, `description`, and `is_active`.
   - `app/api/jobs.py` enforces `require_hr`, validates `JobCreate` (`app/schemas/job.py`), and calls `embedding_service.generate_job_embedding()` (`models/gemini-embedding-001`, 768 dimensions).
   - `JobRepository.create()` persists the `Job` ORM row (`public.jobs`) with its `Vector(768)` embedding.
   - If `is_active` is `true`, FastAPI schedules `evaluate_job_against_existing_resumes` in `BackgroundTasks` and immediately returns `201 Created` (`JobResponse`).
2. **Job Updates (`PATCH /api/jobs/{job_id}`)**:
   - `app/api/jobs.py` validates `job_id` as a UUID and verifies ownership (`job.created_by == current_user.id`).
   - If `title` or `description` changed, it regenerates the 768-dim embedding and updates the record via `JobRepository.update()`.
   - Whenever an active job's content changes or an inactive job is re-activated, `evaluate_job_against_existing_resumes` is automatically scheduled in the background.
3. **Background Existing-Resume Scoring (`app/tasks/resume_processing.py`)**:
   - Opens a short `session_scope()` and calls `ResumeRepository.find_completed_resumes_for_job()`, computing cosine similarity (`1 - (embedding <=> job_embedding)`) natively in PostgreSQL via `pgvector`.
   - Evaluates each resume concurrently (`ThreadPoolExecutor(max_workers=3)`) via `gemini_service.evaluate_candidate_with_gemini()` outside any open DB transaction.
   - Each worker opens its own dedicated `session_scope()` and persists results via `ScoreRepository.upsert_completed()` (or `upsert_failed()` on per-item failure) using PostgreSQL `ON CONFLICT ON CONSTRAINT unique_resume_job DO UPDATE`.
4. **Ranked Candidate Retrieval (`GET /api/jobs/{job_id}/candidates`)**:
   - `frontend/src/pages/JobCandidates.tsx` requests ranked evaluations.
   - `app/api/jobs.py` verifies ownership and calls `ScoreRepository.list_for_job()`, which eager-loads `Score.resume` and `Resume.candidate` ordered by `evaluation_score DESC NULLS LAST`.
   - Returns `200 OK` (`list[JobCandidateResponse]`).

### Flow C: Candidate Resume Upload, Async AI Pipeline & Polling
1. **PDF Upload (`POST /api/resumes/upload`)**:
   - `frontend/src/components/ResumeUpload.tsx` uploads a PDF via multipart `FormData`.
   - `app/api/resumes.py` enforces `require_candidate`, validates `.pdf` extension, MIME type, 10 MB size cap, and `%PDF-` header bytes, and sanitizes the filename.
   - `storage_service.upload_resume_pdf()` saves the file to Supabase Storage under `resumes/{candidate_id}/{uuid}_{filename}`.
   - `ResumeRepository.create()` inserts a `Pending` row into `public.resumes` (automatically removing the Storage object if DB persistence fails).
   - Schedules `process_resume_task(resume.id, storage_path)` in `BackgroundTasks` and immediately returns `201 Created` (`ResumeResponse`).
2. **Background AI Pipeline (`app/tasks/resume_processing.py:process_resume_task`)**:
   - Updates `processing_status` to `Processing` inside a short `session_scope()`.
   - Downloads PDF bytes via `storage_service.download_resume_pdf()`, extracts text with PyMuPDF (`app/services/pdf_service.py`), and persists `raw_text` early via `ResumeRepository.update_raw_text()`.
   - Runs `gemini_service.parse_resume_with_gemini()` (producing validated `ParsedResume` JSON with `gemini-3.5-flash-lite` → `gemini-3.5-flash` fallback) and `embedding_service.generate_resume_embedding()` (768-dim vector) outside any open DB transaction.
   - Saves `parsed_data` and `embedding` via `ResumeRepository.update_parsed_and_embedding()`, then queries all active jobs ranked by `pgvector` cosine distance via `matching_service.find_matching_active_jobs()` → `JobRepository.find_active_matching_jobs()`.
   - Evaluates all matched active jobs concurrently (`ThreadPoolExecutor(max_workers=3)`), upserting `Completed` or `Failed` score records per job via dedicated worker `session_scope()` sessions.
   - Updates `processing_status` to `Completed` (or `Failed` if an unrecoverable pipeline error occurs).
3. **Polling, Retry & Results Viewing**:
   - `frontend/src/pages/CandidateDashboard.tsx` polls `GET /api/resumes/{resume_id}/status` every 2.5 seconds until `Completed` or `Failed`.
   - Failed resumes can be re-queued via `POST /api/resumes/{resume_id}/retry`, which resets `processing_status` to `Pending` and re-schedules `process_resume_task`.
   - `frontend/src/pages/ResumeResults.tsx` calls `GET /api/resumes/{resume_id}/results` → `ScoreRepository.list_for_resume()` (eager-loaded with `Score.job`, ordered by `evaluation_score DESC NULLS LAST`) and returns `200 OK` (`list[ResumeResultResponse]`).

### Flow D: Health & Readiness Check (`GET /health`)
- `app/api/health.py` calls `check_database_connection()` (runs `SELECT 1` via SQLAlchemy and queries `public.alembic_version`) and `check_supabase_connection()` (verifies Supabase Storage reachability).
- Returns `status: "ok"` when PostgreSQL is reachable or `"degraded"` otherwise, along with the active `alembic_revision`.

---

## 4. API Endpoint Reference

| Method & Endpoint | Router File | Auth & Ownership | Request / Query | Response Model | Repositories / Services |
|---|---|---|---|---|---|
| `GET /health` | `app/api/health.py` | Public | — | `{ status, database, supabase }` | `check_database_connection`, `check_supabase_connection` |
| `POST /api/auth/signup` | `app/api/auth.py` | Public | `SignUpRequest` | `201 SignUpResponse` | Supabase Auth Admin (`create_user`) |
| `GET /api/auth/me` | `app/api/auth.py` | Bearer JWT | — | `200 AuthenticatedUser` | Supabase Auth + `UserRepository.get_by_id` |
| `POST /api/jobs` | `app/api/jobs.py` | `require_hr` | `JobCreate` | `201 JobResponse` | `generate_job_embedding`, `JobRepository.create`, BG scoring |
| `GET /api/jobs` | `app/api/jobs.py` | `require_hr` | `limit`, `offset` | `200 list[JobResponse]` | `JobRepository.list_by_creator` |
| `GET /api/jobs/{job_id}` | `app/api/jobs.py` | `require_hr` + owner | `job_id: UUID` | `200 JobResponse` | `JobRepository.get_by_id` |
| `PATCH /api/jobs/{job_id}` | `app/api/jobs.py` | `require_hr` + owner | `JobUpdate` | `200 JobResponse` | `generate_job_embedding`, `JobRepository.update`, BG re-scoring |
| `GET /api/jobs/{job_id}/candidates` | `app/api/jobs.py` | `require_hr` + owner | `limit`, `offset` | `200 list[JobCandidateResponse]` | `JobRepository.get_by_id`, `ScoreRepository.list_for_job` |
| `POST /api/resumes/upload` | `app/api/resumes.py` | `require_candidate` | Multipart `file` (PDF) | `201 ResumeResponse` | `upload_resume_pdf`, `ResumeRepository.create`, BG pipeline |
| `GET /api/resumes` | `app/api/resumes.py` | `require_candidate` | `limit`, `offset` | `200 list[ResumeResponse]` | `ResumeRepository.list_by_candidate` |
| `GET /api/resumes/{resume_id}` | `app/api/resumes.py` | `require_candidate` + owner | `resume_id: UUID` | `200 ResumeResponse` | `ResumeRepository.get_by_id` |
| `GET /api/resumes/{resume_id}/status` | `app/api/resumes.py` | `require_candidate` + owner | `resume_id: UUID` | `200 ResumeStatusResponse` | `ResumeRepository.get_by_id` |
| `POST /api/resumes/{resume_id}/retry` | `app/api/resumes.py` | `require_candidate` + owner | `resume_id: UUID` | `200 ResumeStatusResponse` | `ResumeRepository.update_status`, BG pipeline |
| `GET /api/resumes/{resume_id}/results` | `app/api/resumes.py` | `require_candidate` + owner | `limit`, `offset` | `200 list[ResumeResultResponse]` | `ResumeRepository.get_by_id`, `ScoreRepository.list_for_resume` |

---

## 5. Transaction, Concurrency & Migration Design

- **Request-Scoped Sessions (`get_db()`)**: Every HTTP request receives a dedicated SQLAlchemy `Session`, rolling back on unhandled exceptions and closing reliably in `finally`.
- **Thread-Isolated Short Transactions (`session_scope()`)**: Background tasks never share a SQLAlchemy `Session` across threads and never hold DB connections open during PDF I/O or Gemini API calls. Each `ThreadPoolExecutor` worker opens a short `session_scope()` solely to commit its database read or upsert.
- **Connection Pooling (`app/database/session.py`)**: Configured with `pool_pre_ping=True`, `DB_POOL_SIZE` (default `5`), `DB_MAX_OVERFLOW` (default `10`), and `DB_POOL_RECYCLE` (default `1800s`), with automatic PgBouncer Transaction Pooler support.
- **Safe Alembic Autogenerate (`alembic/env.py`, `alembic.ini`)**:
  - Dynamically reads `DATABASE_URL` from `app.core.config.get_settings()` so credentials are never duplicated in `alembic.ini`.
  - Uses `include_object` to restrict diffing strictly to application-owned `public` tables (`users`, `jobs`, `resumes`, `scores`), preventing accidental changes to Supabase internal schemas (`auth`, `storage`, `realtime`).
  - Uses `render_item` to emit clean `pgvector.sqlalchemy.Vector(768)` types and a `ruff` post-write hook to auto-format newly generated revisions.

---

## 6. Automation CLI, Tests & Dependencies

### Automation CLI (`backend/manage.py`)
```bash
python manage.py db migrate                  # Apply pending migrations (advisory lock + auto-stamp)
python manage.py db status                   # Show current DB revision vs Alembic head
python manage.py db revision -m "message"    # Autogenerate migration from app/models/* + ruff hook
python manage.py db downgrade [-r -1]        # Roll back migration(s)
python manage.py db sql                      # Render offline PostgreSQL DDL without connecting to DB
python manage.py check                       # Run ruff lint checks and pytest suite
```

### Automated Test Suite (`backend/tests/`)
- `tests/test_database_and_migrations.py`: Verifies URL normalization, pooler detection, ORM metadata/indexes/constraints, single Alembic head, offline PostgreSQL `upgrade`/`downgrade` DDL generation, and legacy database auto-stamping.
- `tests/test_api_routes.py`: Verifies OpenAPI route registration, `/health` `ok`/`degraded` responses, HR job creation/update background scoring triggers, ownership `403` enforcement, and candidate resume results/retry endpoints.

### Dependencies
- **Production (`requirements.txt`)**: `fastapi`, `uvicorn[standard]`, `python-multipart`, `pydantic`, `pydantic-settings`, `python-dotenv`, `sqlalchemy`, `alembic`, `psycopg[binary]`, `pgvector`, `supabase`, `langchain`, `langchain-google-genai`, `pymupdf`.
- **Development (`requirements-dev.txt`)**: `pytest`, `ruff`.
