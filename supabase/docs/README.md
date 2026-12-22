# Supabase Database, Auth & Storage Documentation

## 1. Role of Supabase in the Architecture

Supabase provides three managed platform capabilities for this project:
1. **Managed PostgreSQL + `pgvector`**: Hosts the 4 application tables (`public.users`, `public.jobs`, `public.resumes`, `public.scores`), Alembic's migration tracking table (`public.alembic_version`), and HNSW vector similarity indexes.
2. **Supabase Auth (`auth.users`)**: Manages sign-in, JWT issuance, token refresh, and user metadata (`full_name`, `role`).
3. **Supabase Storage (`storage.buckets`, `storage.objects`)**: Stores candidate PDF resumes privately in the `resumes` bucket (`public = FALSE`).

### Automated Schema Management (SQLAlchemy 2.0 + Alembic)
Schema provisioning and evolution are fully automated using **SQLAlchemy 2.0** and **Alembic** in `backend/`:
- **Source of truth**: ORM models in `backend/app/models/` and versioned migrations in `backend/alembic/versions/`.
- **Baseline migration (`backend/alembic/versions/0001_initial_schema.py`)** handles all database setup in a single reversible revision:
  - Enables `pgvector` (`CREATE EXTENSION IF NOT EXISTS vector`).
  - Creates `public.users`, `public.jobs`, `public.resumes`, and `public.scores` with all check/unique constraints, B-tree indexes, and HNSW cosine vector indexes.
  - Creates `public.match_jobs_for_resume(VECTOR(768))` for SQL/RPC backwards compatibility.
  - Automatically detects Supabase's `auth.users` and `storage.buckets` schemas to add the `auth.users(id)` foreign key, install the `handle_new_user()` trigger, enable Row Level Security (RLS) policies, and create the private `resumes` storage bucket with storage RLS policies.
- **Startup automation & concurrency locking**:
  - When FastAPI starts with `AUTO_RUN_MIGRATIONS=true` (default) and `DATABASE_URL` configured, `backend/app/database/migrations.py` acquires a PostgreSQL advisory lock (`pg_advisory_lock`) and runs `alembic upgrade head`.
- **Automatic legacy adoption**:
  - If an existing Supabase database was previously initialized manually using `supabase/schema.sql` (the 4 application tables exist without an `alembic_version` table), the migration runner automatically detects this state and stamps `0001_initial_schema` before applying newer revisions.
- **Reference SQL snapshots**:
  - `supabase/schema.sql` and `supabase/functions.sql` are preserved strictly as read-only SQL snapshots matching `0001_initial_schema`. Author all future schema changes in `backend/app/models/` and generate migrations with Alembic.

---

## 2. Integration Boundaries & Data Flow

### Component Integration

| Consumer | Connection Mechanism | Supabase Service Used | Purpose |
|---|---|---|---|
| **Frontend** (`frontend/src/services/supabase.ts`) | `@supabase/supabase-js` (Anon key) | Supabase Auth | User sign-in, session persistence, and automatic JWT refresh. |
| **Backend Auth & Storage** (`backend/app/database/supabase.py`, `app/services/storage_service.py`) | `supabase` Python SDK (Service-role key) | Supabase Auth & Storage | Bearer JWT verification, confirmed admin user creation, and private PDF upload/download/delete in the `resumes` bucket. |
| **Backend Data Layer** (`backend/app/database/session.py`, `app/repositories/`) | SQLAlchemy 2.0 + `psycopg` v3 (`DATABASE_URL`) | Supabase PostgreSQL + `pgvector` | Pooled CRUD queries, eager joins, native `pgvector` cosine distance matching, and PostgreSQL `ON CONFLICT` upserts. |
| **Migration Runner** (`backend/app/database/migrations.py`, `backend/alembic/`) | Alembic + `psycopg` v3 (`DATABASE_URL`) | Supabase PostgreSQL | Advisory-locked schema upgrades, rollbacks, and legacy auto-stamping. |

### End-to-End Database & Storage Flow
1. **Authentication Sync**:
   - `POST /api/auth/signup` creates a confirmed user in `auth.users` with `full_name` and `role` metadata.
   - The `handle_new_user()` trigger automatically inserts the profile into `public.users`.
   - Protected API endpoints verify the Bearer JWT against Supabase Auth and load the user's profile and role from `public.users` via `UserRepository.get_by_id()`.
2. **Job Persistence & Existing-Resume Matching**:
   - `POST /api/jobs` and `PATCH /api/jobs/{job_id}` store job details and a 768-dim Gemini embedding in `public.jobs` via `JobRepository`.
   - Background scoring queries completed resumes directly in PostgreSQL using `Resume.embedding.cosine_distance(job_embedding)` via `ResumeRepository`.
3. **Resume Storage, Matching & Score Upserts**:
   - `POST /api/resumes/upload` writes PDF bytes to the private `resumes` bucket (`{candidate_id}/{uuid}_{filename}`) and inserts a `Pending` row into `public.resumes` via `ResumeRepository`.
   - Background processing downloads the PDF from Storage, saves extracted `raw_text`, `parsed_data` (`JSONB`), and `embedding` (`VECTOR(768)`), ranks active jobs natively in PostgreSQL via `Job.embedding.cosine_distance(resume_embedding)`, and upserts Gemini evaluations into `public.scores` using `ON CONFLICT ON CONSTRAINT unique_resume_job DO UPDATE`.

---

## 3. Managed Tables & ORM Mapping

| PostgreSQL Table | SQLAlchemy ORM Model | Repository | Purpose |
|---|---|---|---|
| `public.users` | `backend/app/models/user.py` (`User`) | `UserRepository` | User profiles and roles (`HR` / `Candidate`), synced from `auth.users` via trigger. |
| `public.jobs` | `backend/app/models/job.py` (`Job`) | `JobRepository` | HR job postings with `VECTOR(768)` embeddings and `idx_jobs_embedding_hnsw` cosine index. |
| `public.resumes` | `backend/app/models/resume.py` (`Resume`) | `ResumeRepository` | Candidate PDF metadata, `raw_text`, `parsed_data` (`JSONB`), `VECTOR(768)` embedding, and `processing_status`. |
| `public.scores` | `backend/app/models/score.py` (`Score`) | `ScoreRepository` | Per `(resume_id, job_id)` similarity score, evaluation score, verdict, strengths, weaknesses, and explanation. |
| `public.alembic_version` | Managed by Alembic | `app/database/migrations.py` | Tracks the active schema revision (reported by `GET /health`). |

---

## 4. Required Environment Variables & Pooler Compatibility

Configure these variables in `backend/.env` (see `backend/.env.example`):

| Variable | Supabase Dashboard Location | Used By |
|---|---|---|
| `DATABASE_URL` | Project Settings → Database → Connection string (URI) | SQLAlchemy 2.0 + Alembic |
| `SUPABASE_URL` | Project Settings → API → Project URL | Supabase Auth & Storage SDK |
| `SUPABASE_ANON_KEY` | Project Settings → API → Publishable / Anon key | Supabase SDK fallback & Frontend |
| `SUPABASE_SERVICE_ROLE_KEY` | Project Settings → API → Secret / Service-role key | Backend Auth verification, admin signup, private Storage |
| `AUTO_RUN_MIGRATIONS` | Default `true` | Automatically runs Alembic `upgrade head` on FastAPI startup |

Connection notes:
- `postgres://` and `postgresql://` URIs are automatically normalized to `postgresql+psycopg://`.
- **Session Pooler (port `5432`)** and **Direct connections** work out of the box for both SQLAlchemy and Alembic.
- **Transaction Pooler (port `6543` / `*.pooler.supabase.com`)** is automatically detected by `Settings.is_transaction_pooler`, disabling `psycopg` server-side prepared statements (`prepare_threshold=None`) to prevent `DuplicatePreparedStatement` errors.

---

## 5. Migration & Verification Commands

Run from the repository root (`AI_Resume_Screener/`):

```bash
npm run db:migrate                      # Apply all pending migrations (with auto-stamp)
npm run db:status                       # Compare current DB revision against Alembic head
npm run db:revision -- "add_column"     # Autogenerate a new migration from backend/app/models/*
npm run db:downgrade                    # Roll back the most recent migration
npm run db:sql                          # Preview offline PostgreSQL DDL without connecting to DB
```

Verify live PostgreSQL connectivity, active `alembic_revision`, and Supabase Storage reachability via `GET http://localhost:8000/health`.

---

## 6. Files in This Folder & Security Features

### Folder Contents

| File | Purpose |
|---|---|
| `schema.sql` | Baseline SQL reference snapshot matching Alembic revision `0001_initial_schema` (tables, indexes, HNSW indexes, `handle_new_user()` trigger, RLS policies, private `resumes` bucket). |
| `functions.sql` | Reference SQL snapshot for `public.match_jobs_for_resume(query_embedding VECTOR(768))` (also created in `0001_initial_schema.py` for SQL/RPC compatibility; backend matching now runs natively via SQLAlchemy + `pgvector`). |
| `docs/README.md` | This documentation file. |

### Extensions, Security & Schema Guards
- **`pgvector` (`vector`)**: Stores 768-dimensional Gemini embeddings in `jobs.embedding` and `resumes.embedding` with HNSW cosine-ops indexes (`idx_jobs_embedding_hnsw`, `idx_resumes_embedding_hnsw`).
- **Row Level Security (RLS)**: Protects direct Supabase client table and storage access by user role and ownership (`auth.uid()`).
- **Private Storage Bucket (`resumes`)**: Keeps candidate PDFs private (`public = FALSE`) outside PostgreSQL rows.
- **Alembic Schema Guard (`backend/alembic/env.py`)**: `include_object` scopes `--autogenerate` strictly to application-owned `public` tables so Supabase platform schemas (`auth`, `storage`, `realtime`) are never modified or dropped.
