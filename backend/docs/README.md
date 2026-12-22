# Backend (FastAPI + SQLAlchemy 2.0 + Alembic + LangChain) Documentation

## 1. Architectural Overview & Folder Structure

The `backend/` service is the **API, authentication guard, PostgreSQL/pgvector persistence, migration automation, and AI evaluation layer**. It uses a strict modular layered architecture so HTTP routing, security, data access, external integrations, and background tasks stay cleanly decoupled.

```text
backend/
├── alembic.ini                         # Alembic config + automatic ruff post-write hook
├── manage.py                           # Automation CLI (db migrate/status/revision/downgrade/sql, check)
├── requirements.txt                    # Production dependencies
├── requirements-dev.txt                # Dev/test dependencies (pytest, ruff)
├── ruff.toml                           # Linter & import sorting rules (py313)
├── .env.example                        # Environment variable template
├── alembic/
│   ├── env.py                          # Dynamic DATABASE_URL, Base.metadata, schema scoping, pgvector rendering
│   ├── script.py.mako                  # Revision template with pgvector import
│   └── versions/
│       └── 0001_initial_schema.py      # Reversible baseline schema (pgvector, 4 tables, HNSW, trigger, RLS, bucket, RPC)
├── app/
│   ├── main.py                         # FastAPI create_app() factory, lifespan (env check + auto-migrations + pool disposal)
│   ├── api/                            # Thin HTTP routers (validation, ownership checks, serialization)
│   │   ├── health.py                   # GET /health
│   │   ├── auth.py                     # POST /api/auth/signup, GET /api/auth/me
│   │   ├── jobs.py                     # /api/jobs/* (HR endpoints)
│   │   └── resumes.py                  # /api/resumes/* (Candidate endpoints)
│   ├── core/                           # Configuration & JWT/RBAC security
│   │   ├── config.py                   # pydantic-settings, URL normalization, PgBouncer pooler detection
│   │   └── security.py                 # get_current_user, require_hr, require_candidate
│   ├── database/                       # Engine, sessions, migrations, Supabase Auth/Storage client
│   │   ├── base.py                     # SQLAlchemy 2.0 DeclarativeBase + naming conventions
│   │   ├── session.py                  # Pooled engine, get_db(), session_scope(), check_database_connection(), dispose_engine()
│   │   ├── migrations.py               # Programmatic Alembic runner with pg_advisory_lock + legacy auto-stamp
│   │   └── supabase.py                 # Cached Supabase client (strictly Auth & Storage)
│   ├── models/                         # SQLAlchemy 2.0 ORM table definitions
│   │   ├── user.py                     # public.users
│   │   ├── job.py                      # public.jobs (Vector(768) + HNSW)
│   │   ├── resume.py                   # public.resumes (JSONB + Vector(768) + HNSW)
│   │   └── score.py                    # public.scores (UNIQUE (resume_id, job_id))
│   ├── repositories/                   # All SQLAlchemy queries, pgvector searches, and upserts
│   │   ├── user_repository.py          # UserRepository
│   │   ├── job_repository.py           # JobRepository
│   │   ├── resume_repository.py        # ResumeRepository
│   │   └── score_repository.py         # ScoreRepository
│   ├── schemas/                        # Pydantic request/response and Gemini structured output models
│   │   ├── auth.py                     # SignUpRequest, SignUpResponse
│   │   ├── job.py                      # JobCreate, JobUpdate, JobResponse
│   │   ├── resume.py                   # ResumeResponse, ResumeStatusResponse
│   │   └── score.py                    # ParsedResume, CandidateEvaluation, ResumeResultResponse, JobCandidateResponse
│   ├── services/                       # External integrations & domain utilities
│   │   ├── storage_service.py          # Supabase private "resumes" bucket upload/download/delete
│   │   ├── pdf_service.py              # PyMuPDF text extraction & validation
│   │   ├── embedding_service.py        # Gemini 768-dim embeddings (models/gemini-embedding-001)
│   │   ├── gemini_service.py           # LangChain + Gemini structured chains with model fallback
│   │   └── matching_service.py         # Active job pgvector semantic matching wrapper
│   └── tasks/
│       └── resume_processing.py        # BackgroundTasks pipelines (process_resume_task, evaluate_job_against_existing_resumes)
└── tests/
    ├── test_database_and_migrations.py # Settings, ORM metadata, offline Alembic SQL, legacy auto-stamp tests
    └── test_api_routes.py              # Route registration, health, RBAC/ownership, job/resume flow tests
```

### Layered Dependency Diagram

```mermaid
flowchart TD
    FE["Frontend React App (frontend/src/services/api.ts)"]
    MAIN["FastAPI App & Lifespan (backend/app/main.py)"]
    API["API Routers (backend/app/api/)"]
    SEC["JWT & RBAC Security (backend/app/core/security.py)"]
    SCH["Pydantic Schemas (backend/app/schemas/)"]
    SVC["Services (backend/app/services/)"]
    BG["BackgroundTasks (backend/app/tasks/resume_processing.py)"]
    REPO["Repositories (backend/app/repositories/)"]
    MOD["ORM Models (backend/app/models/)"]
    DB["SQLAlchemy Pool & Alembic (backend/app/database/ & backend/alembic/)"]
    PG["Supabase PostgreSQL + pgvector"]
    SB["Supabase Auth & Private Storage"]
    AI["Google Gemini API (Chat + Embeddings)"]

    FE -->|HTTPS JSON / Multipart + Bearer JWT| MAIN
    MAIN --> API
    API --> SEC
    API --> SCH
    API --> SVC
    API --> REPO
    API -->|Schedules async work| BG
    SEC -->|Verify JWT| SB
    SEC -->|Load role| REPO
    BG --> SVC
    BG --> REPO
    SVC -->|PDF Storage| SB
    SVC -->|LLM & Embeddings| AI
    REPO --> MOD
    MOD --> DB
    DB -->|Pooled psycopg v3 + Vector(768)| PG
```

---

## 2. Startup & Automated Migration Lifecycle

Every time Uvicorn starts `app.main:app`, FastAPI's `lifespan` automates configuration validation, schema migration, and graceful shutdown:

```mermaid
flowchart LR
    START["Uvicorn starts backend/app/main.py"] --> ENV["Load & validate Settings (backend/app/core/config.py)"]
    ENV --> CHECK{"AUTO_RUN_MIGRATIONS=true & DATABASE_URL set?"}
    CHECK -->|No| SERVE["Serve HTTP traffic"]
    CHECK -->|Yes| LOCK["Acquire pg_advisory_lock (backend/app/database/migrations.py)"]
    LOCK --> INSPECT{"Legacy tables exist without alembic_version?"}
    INSPECT -->|Yes| STAMP["Auto-stamp 0001_initial_schema"]
    INSPECT -->|No| UPGRADE["Run alembic upgrade head"]
    STAMP --> UPGRADE
    UPGRADE --> UNLOCK["Release pg_advisory_lock"]
    UNLOCK --> SERVE
    SERVE -->|Shutdown signal| DISPOSE["dispose_engine() closes SQLAlchemy pool"]
```

---

## 3. End-to-End Request / Response Flows

### Flow A: Authentication & Role Resolution

1. **Sign-Up (`POST /api/auth/signup`)**
   - `frontend/src/pages/Login.tsx` → `AuthContext.signUp()` → `api.ts:signUpUser()` sends `{ email, password, full_name, role }`.
   - `backend/app/api/auth.py` validates `SignUpRequest` (`app/schemas/auth.py`) and calls Supabase Auth Admin (`client.auth.admin.create_user(..., email_confirm=True)`).
   - Supabase's `on_auth_user_created` trigger (`handle_new_user()`, created by `0001_initial_schema.py`) automatically inserts the user profile into `public.users`.
   - Returns `201 Created` (`SignUpResponse`).
2. **Sign-In & Session Profile (`GET /api/auth/me`)**
   - `AuthContext.tsx` calls `supabase.auth.signInWithPassword()` directly against Supabase Auth and receives a JWT `access_token`.
   - `api.ts:authorizedFetch()` attaches `Authorization: Bearer <jwt>` (and auto-refreshes + retries once on `401`).
   - `backend/app/core/security.py:get_current_user()` verifies the JWT via Supabase Auth, parses the UUID, and loads the profile + `role` via `UserRepository.get_by_id()` (SQLAlchemy `get_db()`).
   - Returns `200 OK` (`AuthenticatedUser`), and `frontend/src/App.tsx` routes the user to `/hr` or `/candidate`.

```mermaid
sequenceDiagram
    participant UI as frontend/src/pages/Login.tsx
    participant CTX as frontend/src/context/AuthContext.tsx
    participant AUTH_API as backend/app/api/auth.py
    participant SEC as backend/app/core/security.py
    participant UREPO as backend/app/repositories/user_repository.py
    participant SBAUTH as Supabase Auth + Trigger
    participant PG as PostgreSQL (public.users)

    UI->>CTX: Submit signup (email, password, full_name, role)
    CTX->>AUTH_API: POST /api/auth/signup
    AUTH_API->>SBAUTH: auth.admin.create_user(email_confirm=True)
    SBAUTH->>PG: Trigger handle_new_user() -> INSERT public.users
    AUTH_API-->>CTX: 201 SignUpResponse (id, email)

    CTX->>SBAUTH: signInWithPassword()
    SBAUTH-->>CTX: Session (JWT access_token)
    CTX->>AUTH_API: GET /api/auth/me (Bearer JWT)
    AUTH_API->>SEC: get_current_user()
    SEC->>SBAUTH: auth.get_user(jwt)
    SEC->>UREPO: UserRepository.get_by_id(db, user_uuid)
    UREPO->>PG: SELECT * FROM public.users WHERE id = :id
    PG-->>UREPO: User ORM row
    AUTH_API-->>CTX: 200 AuthenticatedUser (redirects to /hr or /candidate)
```

---

### Flow B: HR Job Creation, Editing & Automatic Candidate Re-Scoring

1. **Create Job (`POST /api/jobs`)**
   - `frontend/src/pages/CreateJob.tsx` → `api.ts:createJob()` sends `{ title, description, is_active }`.
   - `backend/app/api/jobs.py` enforces `require_hr`, validates `JobCreate`, and calls `embedding_service.generate_job_embedding()` (`models/gemini-embedding-001`, 768 dims).
   - `JobRepository.create()` inserts the `Job` ORM row (`public.jobs`) with `Vector(768)` and commits.
   - If `is_active` is `True`, schedules `evaluate_job_against_existing_resumes` in FastAPI `BackgroundTasks`.
   - Returns `201 Created` (`JobResponse`) immediately without waiting for background scoring.
2. **Update / Toggle Job (`PATCH /api/jobs/{job_id}`)**
   - `HRDashboard.tsx` / `JobCard.tsx` calls `api.ts:updateJob()`.
   - `jobs.py` verifies `job_id` UUID format and ownership (`job.created_by == current_user.id`).
   - Regenerates the Gemini embedding if `title` or `description` changed and persists via `JobRepository.update()`.
   - Automatically triggers `evaluate_job_against_existing_resumes` whenever an active job's content changes OR an inactive job is re-activated.
3. **Background Existing-Resume Scoring (`evaluate_job_against_existing_resumes`)**
   - Opens a short `session_scope()` and calls `ResumeRepository.find_completed_resumes_for_job(db, job_embedding)`, computing `1 - (embedding <=> job_embedding)` natively in PostgreSQL via `pgvector`.
   - Fans out Gemini evaluations across `ThreadPoolExecutor(max_workers=3)` (outside DB transactions), then opens a dedicated `session_scope()` per worker to upsert each result via `ScoreRepository.upsert_completed()` (or `upsert_failed()` on error).
4. **View Ranked Candidates (`GET /api/jobs/{job_id}/candidates`)**
   - `frontend/src/pages/JobCandidates.tsx` fetches ranked scores via `ScoreRepository.list_for_job()` (eager `joinedload(Score.resume).joinedload(Resume.candidate)` ordered by `evaluation_score DESC NULLS LAST`) and renders them with `useScoreFilterAndSort.ts` + `ScoreCard.tsx`.

```mermaid
sequenceDiagram
    participant UI as frontend/src/pages/CreateJob.tsx
    participant JAPI as backend/app/api/jobs.py
    participant EMB as backend/app/services/embedding_service.py
    participant JREPO as backend/app/repositories/job_repository.py
    participant BG as backend/app/tasks/resume_processing.py
    participant RREPO as backend/app/repositories/resume_repository.py
    participant GEM as backend/app/services/gemini_service.py
    participant SREPO as backend/app/repositories/score_repository.py
    participant PG as PostgreSQL + pgvector

    UI->>JAPI: POST /api/jobs (Bearer JWT + JobCreate)
    JAPI->>EMB: generate_job_embedding(title, description)
    EMB-->>JAPI: 768-dim vector
    JAPI->>JREPO: JobRepository.create(db, ...)
    JREPO->>PG: INSERT INTO public.jobs
    JAPI->>BG: BackgroundTasks.add_task(evaluate_job_against_existing_resumes)
    JAPI-->>UI: 201 JobResponse

    BG->>RREPO: session_scope() -> find_completed_resumes_for_job(job_embedding)
    RREPO->>PG: SELECT id, parsed_data, 1 - (embedding <=> :vec) FROM resumes
    PG-->>BG: [(resume_id, parsed_data, similarity), ...]
    loop Parallel workers (max_workers=3)
        BG->>GEM: evaluate_candidate_with_gemini(...) [no DB tx held]
        GEM-->>BG: CandidateEvaluation (score 0-100, verdict, strengths, weaknesses)
        BG->>SREPO: session_scope() -> ScoreRepository.upsert_completed(...)
        SREPO->>PG: INSERT INTO scores ... ON CONFLICT (resume_id, job_id) DO UPDATE
    end
```

---

### Flow C: Candidate Resume Upload, Async AI Pipeline & Results Polling

1. **Upload PDF (`POST /api/resumes/upload`)**
   - `frontend/src/components/ResumeUpload.tsx` validates `.pdf` extension and `<= 10 MB` size, then sends `FormData` via `api.ts:uploadResume()`.
   - `backend/app/api/resumes.py` enforces `require_candidate`, re-validates extension, content type, size, and `%PDF-` magic header, and sanitizes the filename.
   - `storage_service.upload_resume_pdf()` uploads bytes to Supabase Storage (`resumes/{candidate_id}/{uuid}_{filename}`).
   - `ResumeRepository.create()` inserts a `Pending` row in `public.resumes` (cleaning up the Storage object if DB insert fails).
   - Schedules `process_resume_task(resume.id, storage_path)` in `BackgroundTasks` and returns `201 Created` (`ResumeResponse`).
2. **Async AI Pipeline (`backend/app/tasks/resume_processing.py:process_resume_task`)**
   - Marks `processing_status = "Processing"` in a short `session_scope()`.
   - Downloads PDF bytes via `storage_service.download_resume_pdf()` and extracts text via `pdf_service.extract_text_from_pdf()` (PyMuPDF).
   - Saves `raw_text` early via `ResumeRepository.update_raw_text()`.
   - Runs `gemini_service.parse_resume_with_gemini()` (`ParsedResume` schema) and `embedding_service.generate_resume_embedding()` (768-dim vector) outside any DB transaction.
   - Persists `parsed_data` + `embedding` via `ResumeRepository.update_parsed_and_embedding()` and fetches active jobs ranked by `pgvector` cosine distance via `matching_service.find_matching_active_jobs()` → `JobRepository.find_active_matching_jobs()`.
   - Evaluates each active job concurrently (`ThreadPoolExecutor(max_workers=3)`), upserting `Completed` or `Failed` rows into `public.scores` with per-worker `session_scope()`.
   - Marks `processing_status = "Completed"` (or `"Failed"` on fatal error).
3. **Polling, Retry & Viewing Results**
   - `CandidateDashboard.tsx` polls `GET /api/resumes/{id}/status` every 2.5s until `Completed` or `Failed` (failed resumes can be re-queued via `POST /api/resumes/{id}/retry`).
   - `ResumeResults.tsx` calls `GET /api/resumes/{id}/results` → `ScoreRepository.list_for_resume()` (eager `joinedload(Score.job)`) and renders each match with `ScoreCard.tsx`.

```mermaid
sequenceDiagram
    participant UI as frontend/src/pages/CandidateDashboard.tsx
    participant RAPI as backend/app/api/resumes.py
    participant STOR as backend/app/services/storage_service.py
    participant RREPO as backend/app/repositories/resume_repository.py
    participant BG as backend/app/tasks/resume_processing.py
    participant PDF as backend/app/services/pdf_service.py
    participant AI as gemini_service + embedding_service
    participant MATCH as matching_service + JobRepository
    participant SREPO as backend/app/repositories/score_repository.py
    participant PG as PostgreSQL + pgvector

    UI->>RAPI: POST /api/resumes/upload (PDF multipart + Bearer JWT)
    RAPI->>STOR: upload_resume_pdf(storage_path, pdf_bytes)
    RAPI->>RREPO: ResumeRepository.create(status="Pending")
    RREPO->>PG: INSERT INTO public.resumes
    RAPI->>BG: BackgroundTasks.add_task(process_resume_task)
    RAPI-->>UI: 201 ResumeResponse (Pending)

    par Frontend Polling
        UI->>RAPI: GET /api/resumes/{id}/status (every 2.5s)
        RAPI-->>UI: ResumeStatusResponse (Processing -> Completed)
    and Background AI Pipeline
        BG->>RREPO: session_scope() -> update_status("Processing")
        BG->>STOR: download_resume_pdf(file_path)
        BG->>PDF: extract_text_from_pdf(pdf_bytes)
        BG->>RREPO: session_scope() -> update_raw_text(raw_text)
        BG->>AI: parse_resume_with_gemini() + generate_resume_embedding()
        BG->>RREPO: session_scope() -> update_parsed_and_embedding(...)
        BG->>MATCH: session_scope() -> find_matching_active_jobs(embedding)
        MATCH->>PG: SELECT jobs.*, 1 - (embedding <=> :vec) FROM jobs WHERE is_active
        loop Each Active Job (max_workers=3)
            BG->>AI: evaluate_candidate_with_gemini(...)
            BG->>SREPO: session_scope() -> upsert_completed(...)
            SREPO->>PG: INSERT INTO scores ... ON CONFLICT DO UPDATE
        end
        BG->>RREPO: session_scope() -> update_status("Completed")
    end

    UI->>RAPI: GET /api/resumes/{id}/results
    RAPI->>SREPO: ScoreRepository.list_for_resume(db, resume_id)
    SREPO->>PG: SELECT scores JOIN jobs ORDER BY evaluation_score DESC
    RAPI-->>UI: 200 ResumeResultResponse[]
```

---

## 4. Complete API Endpoint Reference

| Method & Path | Router File | Auth Guard | Request / Query | Response Model | Repositories / Services Used |
|---|---|---|---|---|---|
| `GET /health` | `app/api/health.py` | Public | — | `{ status, database, supabase }` | `check_database_connection()`, `check_supabase_connection()` |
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

1. **Request-Scoped Sessions (`get_db()` in `app/database/session.py`)**:
   - FastAPI injects a fresh SQLAlchemy `Session` per request, rolls back on unhandled exceptions, and closes in `finally`.
2. **Thread-Isolated Short Transactions (`session_scope()` in `app/tasks/resume_processing.py`)**:
   - SQLAlchemy sessions are **not** thread-safe and should never be held open across slow network/LLM requests.
   - Background tasks execute PyMuPDF, Storage downloads, and Gemini API calls *outside* any DB transaction, opening short `with session_scope() as db:` blocks only for DB reads/writes—and one independent session per `ThreadPoolExecutor(max_workers=3)` worker.
3. **Connection Pooling & Supabase PgBouncer Safety**:
   - `get_engine()` configures `pool_pre_ping=True`, `DB_POOL_SIZE` (default `5`), `DB_MAX_OVERFLOW` (default `10`), and `DB_POOL_RECYCLE` (default `1800s`).
   - `Settings.is_transaction_pooler` automatically detects port `6543` / `pooler.supabase.com` and passes `connect_args={"prepare_threshold": None}` to `psycopg` v3.
4. **Safe Autogenerate (`alembic/env.py`)**:
   - `DATABASE_URL` is read dynamically from `app.core.config.get_settings()` (never duplicated in `alembic.ini`).
   - `include_object` restricts diffing strictly to app-owned `public` tables (`users`, `jobs`, `resumes`, `scores`), leaving Supabase platform schemas (`auth`, `storage`, `realtime`) untouched.
   - `render_item` formats `pgvector.sqlalchemy.Vector(768)` cleanly, and `alembic.ini`'s `ruff` post-write hook automatically lints new migration files.

---

## 6. Automation CLI, Tests & Dependencies

### Automation CLI (`backend/manage.py`)
```bash
python manage.py db migrate                  # Apply pending migrations (advisory lock + auto-stamp)
python manage.py db status                   # Show current DB revision vs Alembic head
python manage.py db revision -m "message"    # Autogenerate migration from app/models/* + ruff hook
python manage.py db downgrade [-r -1]        # Roll back migration(s)
python manage.py db sql                      # Render offline PostgreSQL DDL
python manage.py check                       # Run ruff lint checks + pytest suite
```

### Automated Test Suite (`backend/tests/`)
- `tests/test_database_and_migrations.py`: Validates URL normalization, pooler detection, ORM metadata/indexes/constraints, single Alembic head, offline PostgreSQL `upgrade`/`downgrade` DDL generation, and legacy database auto-stamping.
- `tests/test_api_routes.py`: Validates OpenAPI route registration, `/health` `ok`/`degraded` states, HR job creation/update background scoring triggers, ownership `403` guards, and candidate resume results/retry flows.

### Dependencies
- **Production (`requirements.txt`)**: `fastapi`, `uvicorn[standard]`, `python-multipart`, `pydantic`, `pydantic-settings`, `python-dotenv`, `sqlalchemy`, `alembic`, `psycopg[binary]`, `pgvector`, `supabase`, `langchain`, `langchain-google-genai`, `pymupdf`.
- **Development (`requirements-dev.txt`)**: `pytest`, `ruff`.
