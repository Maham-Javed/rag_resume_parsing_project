# Frontend (React + TypeScript + Vite) Documentation

## 1. Role in the Project

The `frontend/` folder provides the **user interface** for both **HR** and **Candidate** roles. It:
- Authenticates users directly via Supabase Auth (`@supabase/supabase-js`)
- Routes users to role-specific dashboards (`/hr` or `/candidate`)
- Sends authenticated REST requests (with `Authorization: Bearer <access_token>`) to the FastAPI backend
- Polls resume processing status and renders AI evaluations, strengths, weaknesses, and separate semantic similarity vs. AI evaluation scores

---

## 2. Navigation & Data Flow

```mermaid
flowchart LR
    LOGIN["Login / Sign Up (Login.tsx)"] -->|Supabase Auth JWT| AUTH["AuthContext.tsx"]
    AUTH -->|GET /api/auth/me| BE["FastAPI Backend"]
    AUTH -->|role = HR| HR["HRDashboard.tsx"]
    HR --> CREATE["CreateJob.tsx (POST /api/jobs)"]
    HR --> CANDS["JobCandidates.tsx (GET /api/jobs/id/candidates)"]
    AUTH -->|role = Candidate| CAND["CandidateDashboard.tsx"]
    CAND --> UPLOAD["ResumeUpload.tsx (POST /api/resumes/upload)"]
    CAND -->|Poll /status| BE
    CAND --> RESULTS["ResumeResults.tsx (GET /api/resumes/id/results)"]
```

---

## 3. Data Sent & Received

- **To/From Supabase Auth (`src/services/supabase.ts`)**:
  - Sends email, password, and signup metadata (`full_name`, `role`).
  - Receives `Session` containing the JWT `access_token`.
- **To/From FastAPI Backend (`src/services/api.ts`)**:
  - Sends `Authorization: Bearer <access_token>` on every API call.
  - Sends JSON payloads for job creation/updates and `FormData` (`file`) for PDF resume uploads.
  - Receives typed JSON (`Job`, `Resume`, `ResumeStatusResponse`, `ResumeResult`, `JobCandidate`).

---

## 4. File-by-File Breakdown

| File | Responsibility |
|---|---|
| `src/main.tsx` | React entry point importing `index.css` and mounting `<App />`. |
| `src/index.css` | Global stylesheet with CSS variables, layout utilities, cards, badges, forms, and responsive grids. |
| `src/App.tsx` | Wraps routes in `<ErrorBoundary>`, defines routes (`/login`, `/hr`, `/hr/jobs/new`, `/hr/jobs/:jobId/candidates`, `/candidate`, `/candidate/resumes/:resumeId/results`), and `ProtectedRoute` role guard. |
| `src/context/AuthContext.tsx` | Manages Supabase `session`, user `profile`, `signIn`, `signUp` (via `/api/auth/signup` without email confirmation), and `signOut`. |
| `src/hooks/useScoreFilterAndSort.ts` | Shared hook for verdict filtering and score sorting across `JobCandidates` and `ResumeResults`. |
| `src/services/supabase.ts` | Initializes the Supabase JS client using `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`. |
| `src/services/api.ts` | Typed `fetch` wrapper with `authorizedFetch()` (automatic Supabase session refresh & retry on `401`), plus `signUpUser` and `retryResumeProcessing`. |
| `src/types/index.ts` | Shared TypeScript interfaces (`UserProfile`, `Job`, `Resume`, `ResumeResult`, `JobCandidate`). |
| `src/components/ErrorBoundary.tsx` | Catches unexpected React rendering errors and displays a recovery screen. |
| `src/components/Navbar.tsx` | Top navigation bar showing user name, role badge, and Sign Out button. |
| `src/components/JobCard.tsx` | Displays a job posting card with active/inactive toggle and "View Candidates" link. |
| `src/components/ResumeUpload.tsx` | PDF upload form with client-side `.pdf` and 10 MB size validation. |
| `src/components/ScoreCard.tsx` | Reusable evaluation card displaying AI Evaluation Score, Semantic Similarity Score, verdict badge, strengths, weaknesses, and explanation. |
| `src/pages/Login.tsx` | Login and Sign-Up page with role selector (`Candidate` / `HR`) and role-based redirect. |
| `src/pages/HRDashboard.tsx` | Lists HR's posted jobs and allows activating/deactivating jobs. |
| `src/pages/CreateJob.tsx` | Form to create a new job posting and trigger Gemini embedding generation. |
| `src/pages/JobCandidates.tsx` | Displays ranked candidates for a job with verdict filtering and score sorting. |
| `src/pages/CandidateDashboard.tsx` | Candidate home screen for uploading PDFs, polling status, retrying failed processing, and opening matching results. |
| `src/pages/ResumeResults.tsx` | Displays all active job evaluations for a candidate's resume with filtering and sorting. |
| `.prettierrc` | Code formatting configuration for TypeScript and TSX files. |

---

## 5. Dependencies (`package.json`)

- **`react` / `react-dom`**: UI rendering library.
- **`react-router-dom`**: Client-side routing and role-protected navigation.
- **`@supabase/supabase-js`**: Supabase Auth client for login, signup, session persistence, and JWT retrieval.
- **`lucide-react`**: Lightweight SVG icons used in buttons and cards.
- **`typescript` / `vite` / `@vitejs/plugin-react`**: Type-checking, fast dev server with Hot Module Replacement (HMR), and production bundling.
