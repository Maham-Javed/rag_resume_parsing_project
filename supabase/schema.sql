-- Reference SQL snapshot matching Alembic baseline revision `0001_initial_schema`.
-- Automated schema management now runs via SQLAlchemy + Alembic in `backend/alembic/`.
-- See `supabase/docs/README.md` for migration commands and legacy auto-stamping behavior.

-- Enable pgvector extension for semantic embeddings
CREATE EXTENSION IF NOT EXISTS vector;

-- 1. Users table (profiles & roles, auth managed by Supabase Auth)
CREATE TABLE IF NOT EXISTS public.users (
    id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL CHECK (role IN ('HR', 'Candidate')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Jobs table
CREATE TABLE IF NOT EXISTS public.jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_by UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    embedding VECTOR(768),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. Resumes table
CREATE TABLE IF NOT EXISTS public.resumes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    candidate_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    file_path TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    raw_text TEXT,
    parsed_data JSONB,
    embedding VECTOR(768),
    processing_status TEXT NOT NULL DEFAULT 'Pending'
        CHECK (processing_status IN ('Pending', 'Processing', 'Completed', 'Failed')),
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 4. Scores table
CREATE TABLE IF NOT EXISTS public.scores (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    resume_id UUID NOT NULL REFERENCES public.resumes(id) ON DELETE CASCADE,
    job_id UUID NOT NULL REFERENCES public.jobs(id) ON DELETE CASCADE,
    similarity_score DOUBLE PRECISION,
    evaluation_score DOUBLE PRECISION,
    strengths JSONB NOT NULL DEFAULT '[]'::jsonb,
    weaknesses JSONB NOT NULL DEFAULT '[]'::jsonb,
    verdict TEXT CHECK (verdict IN ('Strong Match', 'Potential Match', 'Low Match')),
    explanation TEXT,
    status TEXT NOT NULL DEFAULT 'Pending'
        CHECK (status IN ('Pending', 'Completed', 'Failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_resume_job UNIQUE (resume_id, job_id)
);

-- Indexes for query performance
CREATE INDEX IF NOT EXISTS idx_jobs_created_by ON public.jobs(created_by);
CREATE INDEX IF NOT EXISTS idx_jobs_is_active ON public.jobs(is_active);
CREATE INDEX IF NOT EXISTS idx_resumes_candidate_id ON public.resumes(candidate_id);
CREATE INDEX IF NOT EXISTS idx_resumes_status ON public.resumes(processing_status);
CREATE INDEX IF NOT EXISTS idx_scores_resume_id ON public.scores(resume_id);
CREATE INDEX IF NOT EXISTS idx_scores_job_id ON public.scores(job_id);
CREATE INDEX IF NOT EXISTS idx_scores_job_eval ON public.scores(job_id, evaluation_score DESC);

-- Vector similarity indexes (cosine distance)
CREATE INDEX IF NOT EXISTS idx_jobs_embedding_hnsw
    ON public.jobs USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_resumes_embedding_hnsw
    ON public.resumes USING hnsw (embedding vector_cosine_ops);

-- Trigger to sync new Supabase Auth users into public.users
CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    user_role TEXT;
    user_full_name TEXT;
BEGIN
    user_role := COALESCE(NEW.raw_user_meta_data->>'role', 'Candidate');
    IF user_role NOT IN ('HR', 'Candidate') THEN
        user_role := 'Candidate';
    END IF;

    user_full_name := COALESCE(
        NULLIF(TRIM(NEW.raw_user_meta_data->>'full_name'), ''),
        SPLIT_PART(NEW.email, '@', 1)
    );

    INSERT INTO public.users (id, full_name, email, role)
    VALUES (NEW.id, user_full_name, NEW.email, user_role)
    ON CONFLICT (id) DO NOTHING;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
    AFTER INSERT ON auth.users
    FOR EACH ROW EXECUTE FUNCTION public.handle_new_user();

-- Enable Row Level Security (RLS)
ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.resumes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.scores ENABLE ROW LEVEL SECURITY;

-- RLS Policies: users
CREATE POLICY "Users can view own profile"
    ON public.users FOR SELECT
    USING (auth.uid() = id);

CREATE POLICY "Users can update own profile"
    ON public.users FOR UPDATE
    USING (auth.uid() = id)
    WITH CHECK (auth.uid() = id);

-- RLS Policies: jobs
CREATE POLICY "Authenticated users can view active jobs"
    ON public.jobs FOR SELECT
    USING (is_active = TRUE OR created_by = auth.uid());

CREATE POLICY "HR can insert own jobs"
    ON public.jobs FOR INSERT
    WITH CHECK (
        created_by = auth.uid()
        AND EXISTS (
            SELECT 1 FROM public.users u
            WHERE u.id = auth.uid() AND u.role = 'HR'
        )
    );

CREATE POLICY "HR can update own jobs"
    ON public.jobs FOR UPDATE
    USING (
        created_by = auth.uid()
        AND EXISTS (
            SELECT 1 FROM public.users u
            WHERE u.id = auth.uid() AND u.role = 'HR'
        )
    )
    WITH CHECK (created_by = auth.uid());

CREATE POLICY "HR can delete own jobs"
    ON public.jobs FOR DELETE
    USING (
        created_by = auth.uid()
        AND EXISTS (
            SELECT 1 FROM public.users u
            WHERE u.id = auth.uid() AND u.role = 'HR'
        )
    );

-- RLS Policies: resumes
CREATE POLICY "Candidates can view own resumes"
    ON public.resumes FOR SELECT
    USING (candidate_id = auth.uid());

CREATE POLICY "HR can view resumes scored for their jobs"
    ON public.resumes FOR SELECT
    USING (
        EXISTS (
            SELECT 1
            FROM public.scores s
            JOIN public.jobs j ON j.id = s.job_id
            WHERE s.resume_id = resumes.id
              AND j.created_by = auth.uid()
        )
    );

CREATE POLICY "Candidates can insert own resumes"
    ON public.resumes FOR INSERT
    WITH CHECK (
        candidate_id = auth.uid()
        AND EXISTS (
            SELECT 1 FROM public.users u
            WHERE u.id = auth.uid() AND u.role = 'Candidate'
        )
    );

CREATE POLICY "Candidates can delete own resumes"
    ON public.resumes FOR DELETE
    USING (candidate_id = auth.uid());

-- RLS Policies: scores
CREATE POLICY "Candidates can view scores for own resumes"
    ON public.scores FOR SELECT
    USING (
        EXISTS (
            SELECT 1 FROM public.resumes r
            WHERE r.id = scores.resume_id
              AND r.candidate_id = auth.uid()
        )
    );

CREATE POLICY "HR can view scores for own jobs"
    ON public.scores FOR SELECT
    USING (
        EXISTS (
            SELECT 1 FROM public.jobs j
            WHERE j.id = scores.job_id
              AND j.created_by = auth.uid()
        )
    );

-- Private Storage bucket for resumes
INSERT INTO storage.buckets (id, name, public)
VALUES ('resumes', 'resumes', FALSE)
ON CONFLICT (id) DO NOTHING;

-- Storage RLS Policies for private resumes bucket
CREATE POLICY "Candidates can upload own resume files"
    ON storage.objects FOR INSERT
    TO authenticated
    WITH CHECK (
        bucket_id = 'resumes'
        AND (storage.foldername(name))[1] = auth.uid()::text
    );

CREATE POLICY "Candidates can read own resume files"
    ON storage.objects FOR SELECT
    TO authenticated
    USING (
        bucket_id = 'resumes'
        AND (storage.foldername(name))[1] = auth.uid()::text
    );

CREATE POLICY "Candidates can delete own resume files"
    ON storage.objects FOR DELETE
    TO authenticated
    USING (
        bucket_id = 'resumes'
        AND (storage.foldername(name))[1] = auth.uid()::text
    );
