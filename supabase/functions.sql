-- Reference SQL snapshot matching Alembic baseline revision `0001_initial_schema`.
-- Automated deployment of this function is handled by `backend/alembic/versions/0001_initial_schema.py`.
-- Note: Backend matching now executes natively via SQLAlchemy + pgvector (`JobRepository`).

-- Vector similarity search RPC for matching a resume embedding against all active jobs
CREATE OR REPLACE FUNCTION public.match_jobs_for_resume(
    query_embedding VECTOR(768)
)
RETURNS TABLE (
    job_id UUID,
    title TEXT,
    description TEXT,
    similarity_score DOUBLE PRECISION
)
LANGUAGE sql
STABLE
AS $$
    SELECT
        j.id AS job_id,
        j.title,
        j.description,
        1 - (j.embedding <=> query_embedding) AS similarity_score
    FROM public.jobs j
    WHERE j.is_active = TRUE
      AND j.embedding IS NOT NULL
    ORDER BY j.embedding <=> query_embedding ASC;
$$;
