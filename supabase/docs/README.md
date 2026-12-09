# Supabase Database & Storage Documentation

## 1. Why This Folder Exists

Supabase automatically manages built-in platform schemas (`auth` for authentication, `storage` for object metadata, and `realtime`). However, Supabase does **not** automatically create your custom application tables, vector indexes, Row Level Security (RLS) rules, or custom SQL RPC functions.

Because this project avoids ORMs and migration tools like SQLAlchemy/Alembic, `supabase/` serves as the **version-controlled SQL source of truth** for:
- Enabling `pgvector`
- Defining the 4 custom application tables (`users`, `jobs`, `resumes`, `scores`)
- Enforcing RLS policies and private Storage bucket permissions
- Syncing new `auth.users` signups into `public.users`
- Defining the `match_jobs_for_resume` vector similarity RPC

---

## 2. How This Folder Relates to the Project

```mermaid
flowchart LR
    FE["Frontend (React + Supabase JS)"] -->|Sign In / Sign Up JWT| AUTH["Supabase Auth (auth.users)"]
    AUTH -->|Trigger handle_new_user| USERS["public.users"]
    BE["Backend (FastAPI + Service Role)"] -->|Store & Query Jobs / Resumes / Scores| DB["Supabase PostgreSQL + pgvector"]
    BE -->|Upload & Download PDFs| BUCKET["Private Storage Bucket (resumes)"]
    BE -->|RPC match_jobs_for_resume| RPC["functions.sql Vector Search"]
    RPC --> DB
```

---

## 3. Data Flow (Sent & Received)

1. **Authentication Sync**:
   - Frontend sends signup credentials + `role` metadata to Supabase Auth.
   - `handle_new_user()` trigger in `schema.sql` automatically inserts a row into `public.users`.
2. **Job Creation**:
   - Backend sends `title`, `description`, `is_active`, and a `768`-dimensional Gemini embedding to `public.jobs`.
3. **Resume Upload & Processing**:
   - Backend uploads PDF bytes to the private `resumes` Storage bucket under `{candidate_id}/{uuid}_{filename}` and inserts a `Pending` row into `public.resumes`.
   - Background task downloads the PDF from Storage, extracts text, parses JSON (`parsed_data`), generates a `768`-dim embedding, and calls `match_jobs_for_resume(query_embedding)` RPC.
   - Database returns matching active jobs with cosine `similarity_score`.
   - Backend upserts AI evaluation results into `public.scores` with `UNIQUE (resume_id, job_id)`.

---

## 4. Files in This Folder

| File | Purpose |
|---|---|
| `schema.sql` | Enables `vector` extension; creates `users`, `jobs`, `resumes`, `scores`; adds B-tree & HNSW indexes; creates `handle_new_user()` trigger; enables RLS & policies; creates private `resumes` storage bucket and storage RLS policies. |
| `functions.sql` | Defines `public.match_jobs_for_resume(query_embedding VECTOR(768))` using cosine distance (`<=>`) to return all active jobs and their similarity scores. |

---

## 5. Database Extensions & Features Used

- **`pgvector` (`vector`)**: Stores 768-dimensional Gemini embeddings in `jobs.embedding` and `resumes.embedding` and enables fast cosine-similarity search with HNSW indexes.
- **Row Level Security (RLS)**: Protects direct table and storage access by user role and ownership (`auth.uid()`).
- **Supabase Storage (`storage.buckets`)**: Stores candidate PDF files privately (`public = FALSE`) rather than inside PostgreSQL rows.
