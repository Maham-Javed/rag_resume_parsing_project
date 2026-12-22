import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.resume import Resume


class ResumeRepository:
    """Data access layer for public.resumes."""

    @staticmethod
    def create(
        db: Session,
        *,
        candidate_id: uuid.UUID,
        file_path: str,
        original_filename: str,
        processing_status: str = "Pending",
    ) -> Resume:
        """Insert and return a newly uploaded resume record."""
        resume = Resume(
            candidate_id=candidate_id,
            file_path=file_path,
            original_filename=original_filename,
            processing_status=processing_status,
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        return resume

    @staticmethod
    def get_by_id(db: Session, resume_id: uuid.UUID) -> Resume | None:
        """Fetch a resume record by primary key UUID."""
        return db.get(Resume, resume_id)

    @staticmethod
    def list_by_candidate(
        db: Session,
        candidate_id: uuid.UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Resume]:
        """List resumes uploaded by a candidate, newest first."""
        stmt = (
            select(Resume)
            .where(Resume.candidate_id == candidate_id)
            .order_by(Resume.uploaded_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(db.scalars(stmt).all())

    @staticmethod
    def update_status(db: Session, resume_id: uuid.UUID, status: str) -> None:
        """Update only processing_status for a resume."""
        db.execute(
            update(Resume)
            .where(Resume.id == resume_id)
            .values(processing_status=status)
        )
        db.commit()

    @staticmethod
    def update_raw_text(db: Session, resume_id: uuid.UUID, raw_text: str) -> None:
        """Persist extracted PDF text early in the processing pipeline."""
        db.execute(
            update(Resume).where(Resume.id == resume_id).values(raw_text=raw_text)
        )
        db.commit()

    @staticmethod
    def update_parsed_and_embedding(
        db: Session,
        resume_id: uuid.UUID,
        *,
        parsed_data: dict[str, Any],
        embedding: list[float],
    ) -> None:
        """Persist structured Gemini parsed_data and 768-dim vector embedding."""
        db.execute(
            update(Resume)
            .where(Resume.id == resume_id)
            .values(parsed_data=parsed_data, embedding=embedding)
        )
        db.commit()

    @staticmethod
    def find_completed_resumes_for_job(
        db: Session,
        job_embedding: list[float],
    ) -> list[tuple[uuid.UUID, dict[str, Any], float]]:
        """Fetch completed resumes with pgvector cosine similarity against a job embedding."""
        distance = Resume.embedding.cosine_distance(job_embedding)
        stmt = (
            select(
                Resume.id,
                Resume.parsed_data,
                (1.0 - distance).label("similarity_score"),
            )
            .where(
                Resume.processing_status == "Completed",
                Resume.parsed_data.is_not(None),
                Resume.embedding.is_not(None),
            )
            .order_by(distance.asc())
        )
        rows = db.execute(stmt).all()
        return [(row[0], row[1], float(row[2] or 0.0)) for row in rows]
