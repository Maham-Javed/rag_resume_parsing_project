import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.job import Job


class JobRepository:
    """Data access layer for public.jobs including pgvector similarity search."""

    @staticmethod
    def create(
        db: Session,
        *,
        created_by: uuid.UUID,
        title: str,
        description: str,
        is_active: bool,
        embedding: list[float],
    ) -> Job:
        """Insert and return a newly created job posting."""
        job = Job(
            created_by=created_by,
            title=title,
            description=description,
            is_active=is_active,
            embedding=embedding,
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        return job

    @staticmethod
    def get_by_id(db: Session, job_id: uuid.UUID) -> Job | None:
        """Fetch a job posting by primary key UUID."""
        return db.get(Job, job_id)

    @staticmethod
    def list_by_creator(
        db: Session,
        creator_id: uuid.UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Job]:
        """List jobs owned by an HR user, newest first."""
        stmt = (
            select(Job)
            .where(Job.created_by == creator_id)
            .order_by(Job.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(db.scalars(stmt).all())

    @staticmethod
    def update(
        db: Session,
        job: Job,
        *,
        title: str | None = None,
        description: str | None = None,
        is_active: bool | None = None,
        embedding: list[float] | None = None,
    ) -> Job:
        """Update mutable fields on an existing job posting and persist."""
        if title is not None:
            job.title = title
        if description is not None:
            job.description = description
        if is_active is not None:
            job.is_active = is_active
        if embedding is not None:
            job.embedding = embedding

        db.commit()
        db.refresh(job)
        return job

    @staticmethod
    def find_active_matching_jobs(
        db: Session,
        resume_embedding: list[float],
    ) -> list[tuple[Job, float]]:
        """Return all active jobs with pgvector cosine similarity scores (highest first)."""
        distance = Job.embedding.cosine_distance(resume_embedding)
        stmt = (
            select(Job, (1.0 - distance).label("similarity_score"))
            .where(Job.is_active.is_(True), Job.embedding.is_not(None))
            .order_by(distance.asc())
        )
        rows = db.execute(stmt).all()
        return [(row[0], float(row[1] or 0.0)) for row in rows]
