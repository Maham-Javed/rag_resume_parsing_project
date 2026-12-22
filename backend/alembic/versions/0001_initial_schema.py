"""Initial database schema: pgvector, core tables, indexes, triggers, RLS, storage, and RPC.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-22 00:00:00.000000
"""

from collections.abc import Sequence

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Enable pgvector extension
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # 2. Core application tables
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False, unique=True),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.CheckConstraint("role IN ('HR', 'Candidate')", name="users_role_check"),
    )

    op.create_table(
        "jobs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("embedding", pgvector.sqlalchemy.Vector(768), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
    )

    op.create_table(
        "resumes",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "candidate_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("original_filename", sa.Text(), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=True),
        sa.Column("parsed_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("embedding", pgvector.sqlalchemy.Vector(768), nullable=True),
        sa.Column(
            "processing_status",
            sa.Text(),
            server_default=sa.text("'Pending'"),
            nullable=False,
        ),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "processing_status IN ('Pending', 'Processing', 'Completed', 'Failed')",
            name="resumes_processing_status_check",
        ),
    )

    op.create_table(
        "scores",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "resume_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("resumes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("similarity_score", sa.Double(), nullable=True),
        sa.Column("evaluation_score", sa.Double(), nullable=True),
        sa.Column(
            "strengths",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "weaknesses",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("verdict", sa.Text(), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.Text(),
            server_default=sa.text("'Pending'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "verdict IN ('Strong Match', 'Potential Match', 'Low Match')",
            name="scores_verdict_check",
        ),
        sa.CheckConstraint(
            "status IN ('Pending', 'Completed', 'Failed')",
            name="scores_status_check",
        ),
        sa.UniqueConstraint("resume_id", "job_id", name="unique_resume_job"),
    )

    # 3. Query & HNSW vector indexes
    op.create_index("idx_jobs_created_by", "jobs", ["created_by"])
    op.create_index("idx_jobs_is_active", "jobs", ["is_active"])
    op.create_index("idx_resumes_candidate_id", "resumes", ["candidate_id"])
    op.create_index("idx_resumes_status", "resumes", ["processing_status"])
    op.create_index("idx_scores_resume_id", "scores", ["resume_id"])
    op.create_index("idx_scores_job_id", "scores", ["job_id"])
    op.create_index("idx_scores_job_eval", "scores", ["job_id", sa.text("evaluation_score DESC")])

    op.create_index(
        "idx_jobs_embedding_hnsw",
        "jobs",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_index(
        "idx_resumes_embedding_hnsw",
        "resumes",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )

    # 4. Vector similarity RPC function (for SQL/RPC backwards compatibility)
    op.execute(
        """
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
        """
    )

    # 5. Supabase-specific Auth FK, user-sync trigger, RLS policies, and Storage bucket
    # Guarded so the migration also succeeds cleanly on standalone PostgreSQL instances.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'auth' AND table_name = 'users'
            ) THEN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint WHERE conname = 'fk_public_users_auth_users'
                ) THEN
                    ALTER TABLE public.users
                        ADD CONSTRAINT fk_public_users_auth_users
                        FOREIGN KEY (id) REFERENCES auth.users(id) ON DELETE CASCADE;
                END IF;

                CREATE OR REPLACE FUNCTION public.handle_new_user()
                RETURNS TRIGGER
                LANGUAGE plpgsql
                SECURITY DEFINER
                SET search_path = public
                AS $fn$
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
                $fn$;

                DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
                CREATE TRIGGER on_auth_user_created
                    AFTER INSERT ON auth.users
                    FOR EACH ROW EXECUTE FUNCTION public.handle_new_user();

                ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
                ALTER TABLE public.jobs ENABLE ROW LEVEL SECURITY;
                ALTER TABLE public.resumes ENABLE ROW LEVEL SECURITY;
                ALTER TABLE public.scores ENABLE ROW LEVEL SECURITY;

                DROP POLICY IF EXISTS "Users can view own profile" ON public.users;
                CREATE POLICY "Users can view own profile"
                    ON public.users FOR SELECT
                    USING (auth.uid() = id);

                DROP POLICY IF EXISTS "Users can update own profile" ON public.users;
                CREATE POLICY "Users can update own profile"
                    ON public.users FOR UPDATE
                    USING (auth.uid() = id)
                    WITH CHECK (auth.uid() = id);

                DROP POLICY IF EXISTS "Authenticated users can view active jobs" ON public.jobs;
                CREATE POLICY "Authenticated users can view active jobs"
                    ON public.jobs FOR SELECT
                    USING (is_active = TRUE OR created_by = auth.uid());

                DROP POLICY IF EXISTS "HR can insert own jobs" ON public.jobs;
                CREATE POLICY "HR can insert own jobs"
                    ON public.jobs FOR INSERT
                    WITH CHECK (
                        created_by = auth.uid()
                        AND EXISTS (
                            SELECT 1 FROM public.users u
                            WHERE u.id = auth.uid() AND u.role = 'HR'
                        )
                    );

                DROP POLICY IF EXISTS "HR can update own jobs" ON public.jobs;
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

                DROP POLICY IF EXISTS "HR can delete own jobs" ON public.jobs;
                CREATE POLICY "HR can delete own jobs"
                    ON public.jobs FOR DELETE
                    USING (
                        created_by = auth.uid()
                        AND EXISTS (
                            SELECT 1 FROM public.users u
                            WHERE u.id = auth.uid() AND u.role = 'HR'
                        )
                    );

                DROP POLICY IF EXISTS "Candidates can view own resumes" ON public.resumes;
                CREATE POLICY "Candidates can view own resumes"
                    ON public.resumes FOR SELECT
                    USING (candidate_id = auth.uid());

                DROP POLICY IF EXISTS "HR can view resumes scored for their jobs" ON public.resumes;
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

                DROP POLICY IF EXISTS "Candidates can insert own resumes" ON public.resumes;
                CREATE POLICY "Candidates can insert own resumes"
                    ON public.resumes FOR INSERT
                    WITH CHECK (
                        candidate_id = auth.uid()
                        AND EXISTS (
                            SELECT 1 FROM public.users u
                            WHERE u.id = auth.uid() AND u.role = 'Candidate'
                        )
                    );

                DROP POLICY IF EXISTS "Candidates can delete own resumes" ON public.resumes;
                CREATE POLICY "Candidates can delete own resumes"
                    ON public.resumes FOR DELETE
                    USING (candidate_id = auth.uid());

                DROP POLICY IF EXISTS "Candidates can view scores for own resumes" ON public.scores;
                CREATE POLICY "Candidates can view scores for own resumes"
                    ON public.scores FOR SELECT
                    USING (
                        EXISTS (
                            SELECT 1 FROM public.resumes r
                            WHERE r.id = scores.resume_id
                              AND r.candidate_id = auth.uid()
                        )
                    );

                DROP POLICY IF EXISTS "HR can view scores for own jobs" ON public.scores;
                CREATE POLICY "HR can view scores for own jobs"
                    ON public.scores FOR SELECT
                    USING (
                        EXISTS (
                            SELECT 1 FROM public.jobs j
                            WHERE j.id = scores.job_id
                              AND j.created_by = auth.uid()
                        )
                    );
            END IF;

            IF EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'storage' AND table_name = 'buckets'
            ) THEN
                INSERT INTO storage.buckets (id, name, public)
                VALUES ('resumes', 'resumes', FALSE)
                ON CONFLICT (id) DO NOTHING;

                DROP POLICY IF EXISTS "Candidates can upload own resume files" ON storage.objects;
                CREATE POLICY "Candidates can upload own resume files"
                    ON storage.objects FOR INSERT
                    TO authenticated
                    WITH CHECK (
                        bucket_id = 'resumes'
                        AND (storage.foldername(name))[1] = auth.uid()::text
                    );

                DROP POLICY IF EXISTS "Candidates can read own resume files" ON storage.objects;
                CREATE POLICY "Candidates can read own resume files"
                    ON storage.objects FOR SELECT
                    TO authenticated
                    USING (
                        bucket_id = 'resumes'
                        AND (storage.foldername(name))[1] = auth.uid()::text
                    );

                DROP POLICY IF EXISTS "Candidates can delete own resume files" ON storage.objects;
                CREATE POLICY "Candidates can delete own resume files"
                    ON storage.objects FOR DELETE
                    TO authenticated
                    USING (
                        bucket_id = 'resumes'
                        AND (storage.foldername(name))[1] = auth.uid()::text
                    );
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'auth' AND table_name = 'users'
            ) THEN
                DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
            END IF;
        END $$;
        """
    )
    op.execute("DROP FUNCTION IF EXISTS public.handle_new_user()")
    op.execute("DROP FUNCTION IF EXISTS public.match_jobs_for_resume(VECTOR(768))")

    op.drop_index("idx_resumes_embedding_hnsw", table_name="resumes")
    op.drop_index("idx_jobs_embedding_hnsw", table_name="jobs")
    op.drop_index("idx_scores_job_eval", table_name="scores")
    op.drop_index("idx_scores_job_id", table_name="scores")
    op.drop_index("idx_scores_resume_id", table_name="scores")
    op.drop_index("idx_resumes_status", table_name="resumes")
    op.drop_index("idx_resumes_candidate_id", table_name="resumes")
    op.drop_index("idx_jobs_is_active", table_name="jobs")
    op.drop_index("idx_jobs_created_by", table_name="jobs")

    op.drop_table("scores")
    op.drop_table("resumes")
    op.drop_table("jobs")
    op.drop_table("users")
