# AI Resume Screener & Auto-Shortlisting Tool

A web-based AI Resume Screener and Auto-Shortlisting platform where **Candidates** upload their PDF resume once and are automatically matched and evaluated against all active job postings, while **HR** users post jobs, view ranked candidates, and review AI-generated evaluations.

---

## Architecture & Approved Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React.js + TypeScript (Vite) |
| Backend | Python + FastAPI (modular repository architecture) |
| ORM & Migrations | SQLAlchemy 2.0 + Alembic + `psycopg` (v3) + `pgvector` |
| Database & Vector Search | Supabase PostgreSQL + `pgvector` (HNSW cosine index) |
| Authentication | Supabase Auth (JWT + Role-based access) |
| File Storage | Supabase Storage (private `resumes` bucket) |
| AI Orchestration | LangChain (`langchain`, `langchain-google-genai`) |
| LLM & Embeddings | Google Gemini API (`gemini-3.5-flash-lite`, `models/gemini-embedding-001` 768-dim) |
| PDF Extraction | PyMuPDF (`pymupdf`) |
| Background Processing | FastAPI `BackgroundTasks` + thread-safe SQLAlchemy `session_scope()` |

### Database Tables (4 Managed ORM Models)
1. **`public.users`** (`app/models/user.py`) — User profiles and roles (`HR` or `Candidate`), synced from `auth.users` via trigger.
2. **`public.jobs`** (`app/models/job.py`) — HR job postings with `VECTOR(768)` Gemini embeddings and HNSW cosine index.
3. **`public.resumes`** (`app/models/resume.py`) — Candidate PDF metadata, extracted text (`raw_text`), structured JSON (`parsed_data`), `VECTOR(768)` embedding, and `processing_status`.
4. **`public.scores`** (`app/models/score.py`) — Per `(resume_id, job_id)` evaluation records with separate `similarity_score`, `evaluation_score`, `strengths`, `weaknesses`, `verdict`, and `explanation`.

---

## Complete Request–Response Cycle (Frontend → Backend → Database)

```mermaid
sequenceDiagram
    participant U as User Browser (React + Vite)
    participant SAuth as Supabase Auth & Storage
    participant API as FastAPI API Layer
    participant REPO as SQLAlchemy Repositories
    participant BG as BackgroundTasks (session_scope)
    participant AI as LangChain + Gemini API
    participant DB as PostgreSQL + pgvector (Alembic-managed)

    Note over API,DB: 0. Automated Startup Bootstrap
    API->>DB: Acquire pg_advisory_lock -> Auto-stamp if legacy -> Alembic upgrade head

    Note over U,DB: 1. Authentication & Role Resolution
    U->>API: POST /api/auth/signup (email, password, full_name, role)
    API->>SAuth: admin.create_user(email_confirm=True)
    SAuth->>DB: Trigger handle_new_user() inserts row in public.users
    API-->>U: 201 Created
    U->>SAuth: signInWithPassword() -> receives JWT access_token
    U->>API: GET /api/auth/me (Authorization: Bearer JWT)
    API->>SAuth: auth.get_user(JWT)
    API->>REPO: UserRepository.get_by_id(db, user_id)
    REPO->>DB: SELECT * FROM public.users WHERE id = :id
    API-->>U: 200 UserProfile (redirects to /hr or /candidate)

    Note over U,DB: 2. HR Job Creation/Update & Auto-Scoring
    U->>API: POST /api/jobs (or PATCH /api/jobs/{id})
    API->>AI: GoogleGenerativeAIEmbeddings -> 768-dim job vector
    API->>REPO: JobRepository.create / update
    REPO->>DB: INSERT / UPDATE public.jobs (with Vector(768))
    API->>BG: Schedule evaluate_job_against_existing_resumes (if active)
    API-->>U: 201 / 200 JobResponse
    BG->>DB: pgvector cosine_distance on Completed resumes -> Gemini -> UPSERT public.scores

    Note over U,DB: 3. Candidate Resume Upload & AI Matching Pipeline
    U->>API: POST /api/resumes/upload (PDF file + Bearer JWT)
    API->>SAuth: Upload PDF to private "resumes" bucket
    API->>REPO: ResumeRepository.create(status="Pending")
    API->>BG: Schedule process_resume_task(resume_id, file_path)
    API-->>U: 201 ResumeResponse (processing_status = Pending)

    BG->>SAuth: Download PDF bytes
    BG->>BG: PyMuPDF extracts raw_text
    BG->>DB: Short transaction: persist raw_text
    BG->>AI: LangChain + Gemini parses ParsedResume & generates 768-dim embedding
    BG->>DB: Short transaction: save parsed_data + embedding & query pgvector active jobs
    loop Each Active Job (ThreadPoolExecutor max_workers=3)
        BG->>AI: LangChain + Gemini evaluates candidate (CandidateEvaluation)
        BG->>DB: Dedicated session_scope() -> PostgreSQL ON CONFLICT UPSERT public.scores
    end
    BG->>DB: Short transaction: mark processing_status = Completed

    Note over U,DB: 4. Polling & Viewing Results / Ranked Candidates
    U->>API: GET /api/resumes/{id}/status (polled every 2.5s until Completed)
    U->>API: GET /api/resumes/{id}/results (Candidate) -> ScoreRepository.list_for_resume
    U->>API: GET /api/jobs/{id}/candidates (HR) -> ScoreRepository.list_for_job
```

### Modular Backend Layers
1. **API Layer (`backend/app/api/`)**: Thin FastAPI routers (`health.py`, `auth.py`, `jobs.py`, `resumes.py`) handling validation, ownership checks, and serialization.
2. **Security Layer (`backend/app/core/security.py`)**: Verifies JWTs against Supabase Auth and resolves user roles via SQLAlchemy `UserRepository`.
3. **Database & Migrations Layer (`backend/app/database/`, `backend/alembic/`)**:
   - SQLAlchemy 2.0 pooled engine (`session.py`) with automatic Supabase PgBouncer transaction-pooler compatibility (`prepare_threshold=None`).
   - Automated Alembic runner (`migrations.py`) with PostgreSQL advisory locking (`pg_advisory_lock`) and automatic legacy-schema stamping.
4. **ORM Models (`backend/app/models/`)**: Typed SQLAlchemy 2.0 models (`User`, `Job`, `Resume`, `Score`) with `pgvector.sqlalchemy.Vector(768)` columns and HNSW indexes.
5. **Repositories (`backend/app/repositories/`)**: All SQLAlchemy queries, eager joins, `pgvector` cosine distance searches, and PostgreSQL `ON CONFLICT` upserts live here.
6. **Services & Background Tasks (`backend/app/services/`, `backend/app/tasks/`)**: Storage (`storage_service.py`), PDF extraction, Gemini parsing/evaluation, and background pipelines keeping DB transactions short and thread-isolated.

---

## Project Structure

```text
AI_Resume_Screener/
├── backend/
│   ├── alembic/
│   │   ├── versions/
│   │   │   └── 0001_initial_schema.py  # Baseline migration (pgvector, tables, indexes, trigger, RLS, bucket, RPC)
│   │   ├── env.py                      # Dynamic DATABASE_URL, Base.metadata, schema scoping, pgvector render
│   │   └── script.py.mako
│   ├── alembic.ini                     # Alembic config with ruff post-write hook
│   ├── manage.py                       # Automation CLI (db migrate/status/revision/downgrade/sql, check)
│   ├── app/
│   │   ├── api/                        # health.py, auth.py, jobs.py, resumes.py
│   │   ├── core/                       # config.py, security.py
│   │   ├── database/                   # base.py, session.py, migrations.py, supabase.py
│   │   ├── models/                     # user.py, job.py, resume.py, score.py
│   │   ├── repositories/               # user_repository.py, job_repository.py, resume_repository.py, score_repository.py
│   │   ├── schemas/                    # auth.py, job.py, resume.py, score.py
│   │   ├── services/                   # pdf_service.py, gemini_service.py, embedding_service.py, matching_service.py, storage_service.py
│   │   ├── tasks/                      # resume_processing.py
│   │   └── main.py                     # FastAPI app factory & startup migration lifespan
│   ├── tests/                          # Automated unit, migration DDL, and API route tests
│   ├── docs/                           # Backend architecture & data flow docs
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   ├── ruff.toml
│   └── .env.example
├── frontend/
│   ├── docs/                           # Frontend architecture & navigation docs
│   ├── src/                            # React + TypeScript application
│   ├── package.json
│   └── .env.example
├── package.json                        # Root dev runner + DB migration & quality scripts
└── supabase/
    ├── docs/                           # Supabase Auth/Storage & Alembic integration docs
    ├── schema.sql                      # Reference SQL snapshot (now managed via Alembic)
    └── functions.sql                   # Reference SQL snapshot (now managed via Alembic)
```

---

## Setup Instructions

### 1. Supabase Credentials
Create a Supabase project and collect:
- **Database URI (`DATABASE_URL`)**: Supabase Dashboard → Project Settings → Database → Connection string (URI).
- **Project URL (`SUPABASE_URL`)**, **Publishable/Anon Key (`SUPABASE_ANON_KEY`)**, and **Service-Role Key (`SUPABASE_SERVICE_ROLE_KEY`)**.

> **Zero manual SQL setup required:** On first startup (or when running `npm run db:migrate`), Alembic automatically enables `pgvector`, creates the 4 tables, indexes, HNSW vector indexes, `handle_new_user()` auth trigger, RLS policies, private `resumes` storage bucket, and RPC function. If your database already has tables from `supabase/schema.sql`, the runner automatically detects and stamps `0001_initial_schema` safely.

### 2. Backend Setup
```bash
cd backend
python -m venv venv
# Windows PowerShell:
.\venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
```
Copy `backend/.env.example` to `backend/.env` and set:
```env
DATABASE_URL=postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres
AUTO_RUN_MIGRATIONS=true
SUPABASE_URL=https://<your-project>.supabase.co
SUPABASE_ANON_KEY=<your-publishable-key>
SUPABASE_SERVICE_ROLE_KEY=<your-service-role-key>
GEMINI_API_KEY=<your-gemini-api-key>
FRONTEND_URL=http://localhost:5173
```
Run the backend server (migrations run automatically on startup):
```bash
uvicorn app.main:app --reload --port 8000
```

### 3. Frontend Setup
```bash
cd frontend
npm install
```
Copy `frontend/.env.example` to `frontend/.env` and set:
```env
VITE_API_URL=http://localhost:8000
VITE_SUPABASE_URL=https://<your-project>.supabase.co
VITE_SUPABASE_ANON_KEY=<your-publishable-key>
```

---

## Automated Commands (Root `package.json`)

From the project root (`AI_Resume_Screener/`):

| Command | Action |
|---|---|
| `npm run dev` | Starts FastAPI (with auto-migrations) and React/Vite concurrently |
| `npm run db:migrate` | Applies all pending Alembic migrations (with advisory lock + auto-stamp) |
| `npm run db:status` | Shows current DB revision vs. Alembic head revision |
| `npm run db:revision -- "add_notes"` | Autogenerates a new Alembic migration from SQLAlchemy models & auto-lints it |
| `npm run db:downgrade` | Rolls back the most recent Alembic migration (`-1`) |
| `npm run db:sql` | Renders offline PostgreSQL DDL for auditing before deployment |
| `npm run backend:lint` | Runs `ruff` across backend app, Alembic migrations, tests, and CLI |
| `npm run backend:test` | Runs `pytest` suite |
| `npm run backend:check` | Runs both lint and tests in one command |

---

## Production-Grade & Automation Highlights

- **Startup Auto-Migration with Concurrency Lock**: FastAPI `lifespan` runs `run_migrations()` inside a PostgreSQL advisory lock (`pg_advisory_lock`) so multiple app instances booting simultaneously never collide.
- **Automatic Legacy Schema Adoption**: Databases previously initialized with `supabase/schema.sql` are detected and stamped at `0001_initial_schema` automatically before applying newer revisions.
- **Supabase PgBouncer Support**: `Settings.is_transaction_pooler` automatically disables `psycopg` prepared statements on port `6543` / `pooler.supabase.com` URLs.
- **Short, Thread-Isolated Transactions**: Background resume evaluation runs Gemini HTTP calls *outside* DB transactions and opens a dedicated `session_scope()` per `ThreadPoolExecutor` worker.
- **Auto-Re-Scoring on Job Edits**: Creating an active job, editing an active job's title/description, or re-activating an inactive job automatically schedules background scoring against completed resumes.
- **Clean Shutdown**: FastAPI `lifespan` disposes the SQLAlchemy connection pool cleanly on exit.
