# AI Resume Screener & Auto-Shortlisting Tool

A web-based AI Resume Screener and Auto-Shortlisting platform where **Candidates** upload their PDF resume once and are automatically matched and evaluated against all active job postings, while **HR** users post jobs, view ranked candidates, and review AI-generated evaluations.

---

## Architecture & Approved Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React.js + TypeScript (Vite) |
| Backend | Python + FastAPI |
| Database & Vector Search | Supabase PostgreSQL + `pgvector` |
| Authentication | Supabase Auth (JWT + Role-based access) |
| File Storage | Supabase Storage (private `resumes` bucket) |
| AI Orchestration | LangChain (`langchain`, `langchain-google-genai`) |
| LLM & Embeddings | Google Gemini API (`gemini-3.5-flash-lite`, `models/gemini-embedding-001` 768-dim) |
| PDF Extraction | PyMuPDF (`pymupdf`) |
| Background Processing | FastAPI `BackgroundTasks` |

### Database Tables (4 Custom Tables)
1. **`public.users`** — User profiles and roles (`HR` or `Candidate`), synced from `auth.users` via trigger.
2. **`public.jobs`** — HR job postings with `VECTOR(768)` Gemini embeddings.
3. **`public.resumes`** — Candidate PDF metadata, extracted text (`raw_text`), structured JSON (`parsed_data`), `VECTOR(768)` embedding, and `processing_status`.
4. **`public.scores`** — Per `(resume_id, job_id)` evaluation records with separate `similarity_score`, `evaluation_score`, `strengths`, `weaknesses`, `verdict`, and `explanation`.

---

## Complete Request–Response Cycle (Frontend → Backend → Database)

```mermaid
sequenceDiagram
    participant U as User Browser (React + Vite)
    participant SAuth as Supabase Auth & Trigger
    participant API as FastAPI Backend (Uvicorn)
    participant BG as FastAPI BackgroundTasks
    participant AI as LangChain + Gemini API
    participant DB as Supabase PostgreSQL + pgvector + Storage

    Note over U,DB: 1. Authentication & Role Resolution
    U->>API: POST /api/auth/signup (email, password, full_name, role)
    API->>SAuth: admin.create_user(email_confirm=True)
    SAuth->>DB: Trigger handle_new_user() inserts row in public.users
    API-->>U: 201 Created
    U->>SAuth: signInWithPassword() -> receives JWT access_token
    U->>API: GET /api/auth/me (Authorization: Bearer JWT)
    API->>SAuth: auth.get_user(JWT)
    API->>DB: SELECT role FROM public.users WHERE id = user.id
    API-->>U: 200 UserProfile (redirects to /hr or /candidate)

    Note over U,DB: 2. HR Job Creation & Existing Resume Auto-Scoring
    U->>API: POST /api/jobs (title, description, is_active + Bearer JWT)
    API->>AI: GoogleGenerativeAIEmbeddings -> 768-dim job vector
    API->>DB: INSERT INTO public.jobs (with embedding)
    API->>BG: Schedule evaluate_job_against_existing_resumes (if active)
    API-->>U: 201 JobResponse
    BG->>DB: SELECT Completed resumes -> evaluate with Gemini -> UPSERT public.scores

    Note over U,DB: 3. Candidate Resume Upload & AI Matching Pipeline
    U->>API: POST /api/resumes/upload (PDF file + Bearer JWT)
    API->>DB: Upload PDF to private "resumes" bucket & INSERT Pending row
    API->>BG: Schedule process_resume_task(resume_id, file_path)
    API-->>U: 201 ResumeResponse (processing_status = Pending)

    BG->>DB: Download PDF bytes & mark status = Processing
    BG->>BG: PyMuPDF extracts raw_text -> UPDATE public.resumes
    BG->>AI: LangChain + Gemini parses structured JSON (ParsedResume)
    BG->>AI: Gemini Embeddings generates 768-dim resume vector
    BG->>DB: UPDATE public.resumes (parsed_data, embedding)
    BG->>DB: RPC match_jobs_for_resume(embedding) -> active jobs + similarity_score
    loop Each Active Job
        BG->>AI: LangChain + Gemini evaluates candidate (CandidateEvaluation)
        BG->>DB: UPSERT public.scores (on_conflict: resume_id, job_id)
    end
    BG->>DB: UPDATE public.resumes SET processing_status = Completed

    Note over U,DB: 4. Polling & Viewing Results / Ranked Candidates
    U->>API: GET /api/resumes/{id}/status (polled every 2.5s until Completed)
    U->>API: GET /api/resumes/{id}/results (Candidate) -> 200 ResumeResult[]
    U->>API: GET /api/jobs/{id}/candidates (HR) -> 200 JobCandidate[] sorted by score
```

### Step-by-Step Execution Flow
1. **Frontend Request (`frontend/src/services/api.ts`)**:
   - Every protected request uses `authorizedFetch()`, which reads the latest JWT from `supabase.auth.getSession()`, attaches `Authorization: Bearer <token>`, and automatically refreshes the session once if a `401` occurs.
2. **Backend Security & Routing (`backend/app/core/security.py`, `app/api/`)**:
   - FastAPI verifies the JWT via Supabase Auth (`get_current_user`), reads the user's `role` from `public.users`, enforces `require_hr` or `require_candidate`, and validates resource ownership (`created_by` / `candidate_id`).
3. **Database & Storage Operations (`backend/app/database/supabase.py`, `supabase/`)**:
   - The backend writes/reads PostgreSQL tables (`users`, `jobs`, `resumes`, `scores`), stores PDFs in the private `resumes` Storage bucket, and runs cosine similarity searches via the `match_jobs_for_resume` pgvector RPC.
4. **AI Pipeline (`backend/app/tasks/resume_processing.py`, `app/services/`)**:
   - PyMuPDF extracts text, LangChain + Gemini (`gemini-3.5-flash-lite` with `gemini-3.5-flash` fallback) parses structured JSON and evaluates each `(resume, job)` pair, and `models/gemini-embedding-001` generates `768`-dimensional vectors.
5. **Response Back to Frontend**:
   - FastAPI serializes validated Pydantic models (`JobResponse`, `ResumeResponse`, `ResumeResultResponse`, `JobCandidateResponse`) as JSON, and React renders them in `HRDashboard`, `JobCandidates`, `CandidateDashboard`, and `ResumeResults`.

---

## Project Structure

```text
AI_Resume_Screener/
├── backend/
│   ├── app/
│   │   ├── api/               # jobs.py, resumes.py
│   │   ├── core/              # config.py, security.py
│   │   ├── database/          # supabase.py
│   │   ├── schemas/           # job.py, resume.py, score.py
│   │   ├── services/          # pdf_service.py, gemini_service.py, embedding_service.py, matching_service.py
│   │   ├── tasks/             # resume_processing.py
│   │   └── main.py
│   ├── docs/                  # Backend architecture & data flow docs
│   ├── requirements.txt
│   ├── ruff.toml
│   └── .env.example
├── frontend/
│   ├── docs/                  # Frontend architecture & navigation docs
│   ├── src/
│   │   ├── components/        # ErrorBoundary.tsx, Navbar.tsx, JobCard.tsx, ResumeUpload.tsx, ScoreCard.tsx
│   │   ├── context/           # AuthContext.tsx
│   │   ├── hooks/             # useScoreFilterAndSort.ts
│   │   ├── pages/             # Login.tsx, HRDashboard.tsx, CreateJob.tsx, JobCandidates.tsx, CandidateDashboard.tsx, ResumeResults.tsx
│   │   ├── services/          # api.ts, supabase.ts
│   │   ├── types/             # index.ts
│   │   ├── App.tsx
│   │   ├── index.css
│   │   └── main.tsx
│   ├── .prettierrc
│   ├── package.json
│   └── .env.example
├── package.json               # Root concurrent dev runner (npm run dev)
└── supabase/
    ├── docs/                  # Database schema & RPC docs
    ├── schema.sql
    └── functions.sql
```

---

## Setup Instructions

### 1. Supabase Setup
1. Create a Supabase project and obtain your **Project URL**, **Publishable/Anon Key**, and **Secret/Service-Role Key**.
2. Run [supabase/schema.sql](supabase/schema.sql) and [supabase/functions.sql](supabase/functions.sql) in the Supabase SQL Editor (or apply via Supabase MCP).
   - This enables `pgvector`, creates the 4 tables, configures RLS policies, creates the `handle_new_user()` auth trigger, creates the private `resumes` storage bucket, and creates the `match_jobs_for_resume` RPC.

### 2. Backend Setup
```bash
cd backend
python -m venv venv
# Windows PowerShell:
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
Copy `backend/.env.example` to `backend/.env` and set:
```env
SUPABASE_URL=https://<your-project>.supabase.co
SUPABASE_ANON_KEY=<your-publishable-key>
SUPABASE_SERVICE_ROLE_KEY=<your-service-role-key>
GEMINI_API_KEY=<your-gemini-api-key>
FRONTEND_URL=http://localhost:5173
```
Run the backend server:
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
Run the frontend dev server:
```bash
npm run dev
```

---

## Run Both Backend & Frontend Together (One Command)

From the project root (`AI_Resume_Screener/`), run:
```bash
npm install
npm run dev
```
This starts both servers concurrently with automatic reload on file changes:
- **Backend (FastAPI + Uvicorn `--reload`)**: `http://localhost:8000`
- **Frontend (React + Vite HMR)**: `http://localhost:5173`

---

## Production-Grade & Architecture Notes

- **Supabase Client Caching & Dependency Injection**: `get_admin_supabase` injects a cached service-role client (`@lru_cache`) across all routes, and `/health` runs a real PostgreSQL query against `public.users`.
- **Startup Validation**: FastAPI's `lifespan` checks required environment variables (`SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `GEMINI_API_KEY`) on startup.
- **Bounded AI Concurrency**: `resume_processing.py` evaluates multiple jobs concurrently using `ThreadPoolExecutor(max_workers=3)` while isolating per-job failures.
- **In-Process BackgroundTasks**: FastAPI `BackgroundTasks` is ideal for single-instance/portfolio deployments; for multi-worker production scale, move resume processing to a durable worker queue.
