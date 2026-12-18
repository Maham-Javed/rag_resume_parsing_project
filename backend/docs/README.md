# Backend (FastAPI + LangChain) Documentation

## 1. Role in the Project

The `backend/` folder is the **API, security, and AI orchestration layer**. It:
- Verifies Supabase JWTs and enforces `HR` vs. `Candidate` role permissions
- Generates Gemini embeddings for HR job postings
- Accepts candidate PDF uploads, stores them in private Supabase Storage, and runs background processing via FastAPI `BackgroundTasks`
- Runs the AI pipeline (PyMuPDF extraction → LangChain + Gemini structured parsing → Gemini embeddings → `pgvector` matching → LangChain + Gemini candidate evaluation)

---

## 2. Data Flow & AI Pipeline

```mermaid
sequenceDiagram
    participant FE as Frontend (React)
    participant API as FastAPI Endpoints
    participant BG as BackgroundTasks
    participant SB as Supabase (DB + Storage + pgvector)
    participant AI as LangChain + Google Gemini

    FE->>API: POST /api/jobs (Bearer JWT)
    API->>AI: Generate 768-dim job embedding
    AI-->>API: embedding vector
    API->>SB: Insert into public.jobs
    API-->>FE: 201 JobResponse

    FE->>API: POST /api/resumes/upload (PDF + Bearer JWT)
    API->>SB: Upload PDF to private bucket & insert Pending resume
    API->>BG: Schedule process_resume_task
    API-->>FE: 201 ResumeResponse (Pending)

    BG->>SB: Download PDF bytes
    BG->>BG: Extract raw_text via PyMuPDF
    BG->>AI: Parse structured JSON (ParsedResume)
    BG->>AI: Generate 768-dim resume embedding
    BG->>SB: RPC match_jobs_for_resume
    SB-->>BG: Active jobs + similarity_score
    loop Each Active Job
        BG->>AI: Evaluate candidate (CandidateEvaluation)
        BG->>SB: Upsert into public.scores
    end
    BG->>SB: Update resume status to Completed
```

---

## 3. File-by-File Breakdown

| File | Responsibility |
|---|---|
| `app/main.py` | Initializes FastAPI app, startup `lifespan` env validation, centralized logging, global exception handler, CORS middleware (`FRONTEND_URL`), `/health`, `/api/auth/signup` (confirmed signup without email verification), `/api/auth/me`, and registers `jobs` and `resumes` routers. |
| `app/core/config.py` | Loads environment variables (`SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `GEMINI_API_KEY`, `FRONTEND_URL`) using `pydantic-settings`. |
| `app/core/security.py` | Verifies Bearer JWT with Supabase Auth (`get_current_user`) with warning logs on failure, fetches role from `public.users`, and provides `require_hr` / `require_candidate` dependencies. |
| `app/database/supabase.py` | Caches Supabase Python clients (`@lru_cache`), provides the `get_admin_supabase` FastAPI dependency, and runs a real PostgreSQL check in `check_supabase_connection`. |
| `app/schemas/job.py` | Pydantic models for job requests/responses (`JobCreate`, `JobUpdate`, `JobResponse`). |
| `app/schemas/resume.py` | Pydantic models for resume responses and status polling (`ResumeResponse`, `ResumeStatusResponse`). |
| `app/schemas/score.py` | Pydantic models for structured Gemini output (`ParsedResume`, `CandidateEvaluation`) and API results (`ResumeResultResponse`, `JobCandidateResponse`). |
| `app/api/jobs.py` | HR endpoints (with `limit`/`offset` pagination): `POST /api/jobs` (triggers existing-resume evaluation if active), `GET /api/jobs`, `GET /api/jobs/{job_id}`, `PATCH /api/jobs/{job_id}`, `GET /api/jobs/{job_id}/candidates`. |
| `app/api/resumes.py` | Candidate endpoints (with `limit`/`offset` pagination): `POST /api/resumes/upload`, `GET /api/resumes`, `GET /api/resumes/{resume_id}`, `GET /api/resumes/{resume_id}/status`, `POST /api/resumes/{resume_id}/retry`, `GET /api/resumes/{resume_id}/results`. |
| `app/services/pdf_service.py` | Extracts and validates text from PDF bytes using PyMuPDF (`pymupdf`). |
| `app/services/embedding_service.py` | Generates 768-dim embeddings via LangChain `GoogleGenerativeAIEmbeddings` (`models/gemini-embedding-001`). |
| `app/services/gemini_service.py` | Uses LangChain `ChatPromptTemplate` + `ChatGoogleGenerativeAI` with automatic model fallback (`gemini-3.5-flash-lite` → `gemini-3.5-flash`) and `.with_structured_output()` for resume parsing and candidate evaluation. |
| `app/services/matching_service.py` | Calls `match_jobs_for_resume` Supabase RPC to retrieve active jobs ordered by cosine similarity. |
| `app/tasks/resume_processing.py` | Executes the background resume pipeline (`process_resume_task` with early `raw_text` persistence) and auto-evaluates existing completed resumes when HR posts a new active job (`evaluate_job_against_existing_resumes`), using bounded concurrency (`ThreadPoolExecutor(max_workers=3)`) and isolating per-job failures. |
| `ruff.toml` | Python linting and formatting configuration (`py313`). |

---

## 4. Dependencies (`requirements.txt`)

- **`fastapi` / `uvicorn`**: Web framework and ASGI server (with `--reload` for development).
- **`python-multipart`**: Parses multipart form-data for PDF file uploads.
- **`pydantic` / `pydantic-settings` / `python-dotenv`**: Request/response validation and `.env` configuration.
- **`supabase`**: Official Supabase Python client for PostgreSQL, Auth, Storage, and RPC calls.
- **`langchain` / `langchain-google-genai`**: Prompt templates, structured output chains, and Google Gemini LLM/Embedding integrations.
- **`pymupdf`**: Fast text extraction from text-based PDF files.
