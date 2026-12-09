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
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── components/        # Navbar.tsx, JobCard.tsx, ResumeUpload.tsx, ScoreCard.tsx
│   │   ├── context/           # AuthContext.tsx
│   │   ├── pages/             # Login.tsx, HRDashboard.tsx, CreateJob.tsx, JobCandidates.tsx, CandidateDashboard.tsx, ResumeResults.tsx
│   │   ├── services/          # api.ts, supabase.ts
│   │   ├── types/             # index.ts
│   │   ├── App.tsx
│   │   └── main.tsx
│   ├── package.json
│   └── .env.example
└── supabase/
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
