import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, joinedload

from app.models.resume import Resume
from app.models.score import Score


class ScoreRepository:
    """Data access layer for public.scores with idempotent PostgreSQL upserts."""

    @staticmethod
    def upsert_completed(
        db: Session,
        *,
        resume_id: uuid.UUID,
        job_id: uuid.UUID,
        similarity_score: float,
        evaluation_score: float,
        strengths: list[str],
        weaknesses: list[str],
        verdict: str,
        explanation: str,
    ) -> None:
        """Insert or update a completed candidate-job evaluation record."""
        stmt = (
            pg_insert(Score)
            .values(
                resume_id=resume_id,
                job_id=job_id,
                similarity_score=similarity_score,
                evaluation_score=evaluation_score,
                strengths=strengths,
                weaknesses=weaknesses,
                verdict=verdict,
                explanation=explanation,
                status="Completed",
            )
            .on_conflict_do_update(
                constraint="unique_resume_job",
                set_={
                    "similarity_score": similarity_score,
                    "evaluation_score": evaluation_score,
                    "strengths": strengths,
                    "weaknesses": weaknesses,
                    "verdict": verdict,
                    "explanation": explanation,
                    "status": "Completed",
                },
            )
        )
        db.execute(stmt)
        db.commit()

    @staticmethod
    def upsert_failed(
        db: Session,
        *,
        resume_id: uuid.UUID,
        job_id: uuid.UUID,
        similarity_score: float,
    ) -> None:
        """Insert or update a failed evaluation record without overwriting sibling scores."""
        stmt = (
            pg_insert(Score)
            .values(
                resume_id=resume_id,
                job_id=job_id,
                similarity_score=similarity_score,
                status="Failed",
            )
            .on_conflict_do_update(
                constraint="unique_resume_job",
                set_={
                    "similarity_score": similarity_score,
                    "status": "Failed",
                },
            )
        )
        db.execute(stmt)
        db.commit()

    @staticmethod
    def list_for_resume(
        db: Session,
        resume_id: uuid.UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Score]:
        """Fetch job evaluation results for a resume with eager-loaded job details."""
        stmt = (
            select(Score)
            .options(joinedload(Score.job))
            .where(Score.resume_id == resume_id)
            .order_by(Score.evaluation_score.desc().nullslast(), Score.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(db.scalars(stmt).unique().all())

    @staticmethod
    def list_for_job(
        db: Session,
        job_id: uuid.UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Score]:
        """Fetch ranked candidate evaluations for a job with eager-loaded resume & user."""
        stmt = (
            select(Score)
            .options(joinedload(Score.resume).joinedload(Resume.candidate))
            .where(Score.job_id == job_id)
            .order_by(Score.evaluation_score.desc().nullslast(), Score.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(db.scalars(stmt).unique().all())
