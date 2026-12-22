# Supabase Database, Auth & Storage Documentation

## 1. Role of Supabase in the Current Architecture

Supabase provides three platform layers for this project:
1. **Managed PostgreSQL + `pgvector`**: Hosts the 4 application tables (`public.users`, `public.jobs`, `public.resumes`, `public.scores`), Alembic's tracking table (`public.alembic_version`), and HNSW cosine similarity indexes.
2. **Supabase Auth (`auth.users`)**: Manages sign-in, JWT issuance, session refresh, and user metadata (`full_name`, `role`).
3. **Supabase Storage (`storage.buckets` / `storage.objects`)**: Stores candidate PDF resumes privately in the `resumes` bucket (`public = FALSE`).

### Automated Schema Management (SQLAlchemy 2.0 + Alembic)
Previously, schema changes were applied manually from `supabase/schema.sql` and `supabase/functions.sql`. Schema management is now **fully automated with SQLAlchemy 2.0 and Alembic** inside `backend/`:
- **Source of truth**: ORM models in `backend/app/models/` and versioned migrations in `backend/alembic/versions/`.
- **Initial migration (`backend/alembic/versions/0001_initial_schema.py`)** automatically provisions everything in one reversible revision:
  - Enables `pgvector` (`CREATE EXTENSION IF NOT EXISTS vector`)
  - Creates `public.users`, `public.jobs`, `public.resumes`, and `public.scores` with all check/unique constraints, B-tree indexes, and HNSW vector indexes
  - Creates `public.match_jobs_for_resume(VECTOR(768))` for SQL/RPC backwards compatibility
  - Automatically detects Supabase's `auth.users` and `storage.buckets` schemas to attach the `auth.users(id)` foreign key, create the `handle_new_user()` trigger, enable Row Level Security (RLS) policies, and create the private `resumes` bucket + Storage RLS policies
- **Automatic startup migrations & concurrency safety**:
  - When FastAPI boots with `AUTO_RUN_MIGRATIONS=true` (default) and `DATABASE_URL` configured, `backend/app/database/migrations.py` acquires a PostgreSQL advisory lock (`pg_advisory_lock`) and upgrades the database to `head`.
- **Automatic legacy database adoption**:
  - If your Supabase project already has the 4 tables from an earlier manual run of `supabase/schema.sql` (and no `alembic_version` table yet), the migration runner automatically detects them and stamps `0001_initial_schema` before applying any newer revisions.
- **Role of `supabase/schema.sql` and `supabase/functions.sql`**:
  - Kept as read-only SQL reference snapshots matching `0001_initial_schema`. Make all future schema edits in `backend/app/models/` and generate migrations with Alembic instead of editing these `.sql` files manually.

---

## 2. How Supabase Connects to the Application

```mermaid
flowchart LR
    FE["Frontend (React + Supabase JS)"] -->|Sign In / JWT Refresh| AUTH["Supabase Auth (auth.users)"]
    AUTH -->|Trigger handle_new_user| USERS["public.users"]
    BE_AUTH["Backend Auth & Storage (Supabase SDK)"] -->|Verify JWT / Create User| AUTH
    BE_AUTH -->|Upload / Download PDFs| BUCKET["Private Storage Bucket (resumes)"]
    BE_ORM["Backend Repositories (SQLAlchemy 2.0 + pgvector)"] -->|Pooled PostgreSQL URI + Cosine Distance| DB["Supabase PostgreSQL + pgvector"]
    ALEMBIC["Alembic Auto-Migrations (backend/alembic)"] -->|Startup upgrade head + Advisory Lock| DB
```

---

## 3. Managed Tables & SQLAlchemy ORM Mapping

| PostgreSQL Table | SQLAlchemy Model | Repository | Purpose |
|---|---|---|---|
| `public.users` | `app/models/user.py` (`User`) | `UserRepository` | User profiles and roles (`HR` / `Candidate`), synced from `auth.users` by `handle_new_user()`. |
| `public.jobs` | `app/models/job.py` (`Job`) | `JobRepository` | HR job postings with `VECTOR(768)` embeddings and `idx_jobs_embedding_hnsw` cosine index. |
| `public.resumes` | `app/models/resume.py` (`Resume`) | `ResumeRepository` | Candidate PDF metadata, `raw_text`, `parsed_data` (`JSONB`), `VECTOR(768)` embedding, and `processing_status`. |
| `public.scores` | `app/models/score.py` (`Score`) | `ScoreRepository` | Per `(resume_id, job_id)` similarity score, Gemini evaluation score, verdict, strengths, weaknesses, and explanation. |
| `public.alembic_version` | Managed by Alembic | `app/database/migrations.py` | Tracks the active schema migration revision (also exposed at `GET /health`). |

---

## 4. Data Flow (Sent & Received)

1. **Authentication Sync**:
   - `POST /api/auth/signup` calls Supabase Auth Admin (`create_user` with `email_confirm=True` and `full_name`/`role` metadata).
   - `handle_new_user()` trigger automatically inserts the profile row into `public.users`.
   - Protected routes verify the Bearer JWT with Supabase Auth and load the user profile/role via SQLAlchemy (`UserRepository.get_by_id`).
2. **Job Creation, Updates & Re-Scoring**:
   - `POST /api/jobs` and `PATCH /api/jobs/{job_id}` generate a 768-dim Gemini embedding and persist `public.jobs` via `JobRepository`.
   - When an active job is created, edited, or reactivated, `evaluate_job_against_existing_resumes` queries completed resumes using native PostgreSQL `pgvector` cosine distance (`Resume.embedding.cosine_distance(job_embedding)`).
3. **Resume Upload & Background Pipeline**:
   - `POST /api/resumes/upload` stores PDF bytes in the private `resumes` bucket via `app/services/storage_service.py` under `{candidate_id}/{uuid}_{filename}` and creates a `Pending` row via `ResumeRepository`.
   - `process_resume_task` downloads the PDF from Storage, extracts text, runs Gemini parsing + embedding outside open DB transactions, queries active jobs using `Job.embedding.cosine_distance(resume_embedding)`, and upserts evaluations into `public.scores` via PostgreSQL `ON CONFLICT ON CONSTRAINT unique_resume_job DO UPDATE` (using one dedicated `session_scope()` per worker thread).

---

## 5. Required Environment Variables & Pooler Compatibility

Set these in `backend/.env` (see `backend/.env.example`):

| Variable | Where to Find It in Supabase | Used By |
|---|---|---|
| `DATABASE_URL` | Project Settings → Database → Connection string (URI) | SQLAlchemy 2.0 + Alembic |
| `SUPABASE_URL` | Project Settings → API → Project URL | Supabase Auth & Storage SDK |
| `SUPABASE_ANON_KEY` | Project Settings → API → Publishable / Anon key | Supabase SDK fallback & Frontend |
| `SUPABASE_SERVICE_ROLE_KEY` | Project Settings → API → Secret / Service-role key | Backend Auth verification, admin signup, private Storage |
| `AUTO_RUN_MIGRATIONS` | Default `true` | Automatically runs Alembic `upgrade head` on FastAPI startup |

Pooler & URI notes:
- `postgres://` and `postgresql://` URIs are automatically normalized to `postgresql+psycopg://`.
- **Session Pooler (port `5432`)** and **Direct connections** work out of the box.
- **Transaction Pooler (port `6543` / `pooler.supabase.com`)** is automatically detected by `Settings.is_transaction_pooler`, disabling `psycopg` server-side prepared statements (`prepare_threshold=None`) to avoid `DuplicatePreparedStatement` errors.

---

## 6. Database Migration Commands

Run from the repository root (`AI_Resume_Screener/`):

```bash
# Apply all pending migrations (auto-stamps legacy schema.sql databases)
npm run db:migrate

# Check current DB revision vs Alembic head
npm run db:status

# Autogenerate a new migration after updating backend/app/models/*
npm run db:revision -- "add_new_column"

# Roll back the last migration
npm run db:downgrade

# Render raw PostgreSQL DDL offline without connecting to Supabase
npm run db:sql
```

Verify live database connectivity and the active Alembic revision anytime via `GET http://localhost:8000/health` (`database.alembic_revision` and `supabase.connected`).

---

## 7. Files in This Folder

| File | Purpose |
|---|---|
| `schema.sql` | Baseline SQL reference snapshot matching Alembic revision `0001_initial_schema` (tables, indexes, HNSW indexes, `handle_new_user()` trigger, RLS policies, private `resumes` bucket). |
| `functions.sql` | Reference SQL snapshot for `public.match_jobs_for_resume(query_embedding VECTOR(768))` (also created in `0001_initial_schema.py` for SQL/RPC compatibility; backend matching now runs natively via SQLAlchemy + `pgvector`). |
| `docs/README.md` | This documentation file. |

---

## 8. Extensions, Security & Schema Guards

- **`pgvector` (`vector`)**: Stores 768-dimensional Gemini embeddings in `jobs.embedding` and `resumes.embedding` with HNSW cosine-ops indexes (`idx_jobs_embedding_hnsw`, `idx_resumes_embedding_hnsw`).
- **Row Level Security (RLS)**: Protects direct Supabase client table and storage access by user role and ownership (`auth.uid()`).
- **Private Storage Bucket (`resumes`)**: Keeps candidate PDFs private (`public = FALSE`) outside PostgreSQL rows.
- **Alembic Schema Guard (`backend/alembic/env.py`)**: `include_object` restricts `--autogenerate` strictly to application-owned `public` tables so Supabase platform schemas (`auth`, `storage`, `realtime`) are never modified or dropped.
