from sqlalchemy.orm import Session

from app.models.job import Job
from app.repositories.job_repository import JobRepository


def find_matching_active_jobs(
    db: Session,
    resume_embedding: list[float],
) -> list[tuple[Job, float]]:
    """Retrieve all active jobs with pgvector cosine similarity scores via SQLAlchemy."""
    return JobRepository.find_active_matching_jobs(db, resume_embedding)
