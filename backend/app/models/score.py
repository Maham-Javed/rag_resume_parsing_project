import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Double,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.job import Job
    from app.models.resume import Resume


class Score(Base):
    """Per-(resume, job) semantic similarity and Gemini AI evaluation result."""

    __tablename__ = "scores"
    __table_args__ = (
        CheckConstraint(
            "verdict IN ('Strong Match', 'Potential Match', 'Low Match')",
            name="scores_verdict_check",
        ),
        CheckConstraint(
            "status IN ('Pending', 'Completed', 'Failed')",
            name="scores_status_check",
        ),
        UniqueConstraint("resume_id", "job_id", name="unique_resume_job"),
        Index("idx_scores_resume_id", "resume_id"),
        Index("idx_scores_job_id", "job_id"),
        Index("idx_scores_job_eval", "job_id", text("evaluation_score DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    resume_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("resumes.id", ondelete="CASCADE"),
        nullable=False,
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
    )
    similarity_score: Mapped[float | None] = mapped_column(Double, nullable=True)
    evaluation_score: Mapped[float | None] = mapped_column(Double, nullable=True)
    strengths: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    weaknesses: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    verdict: Mapped[str | None] = mapped_column(Text, nullable=True)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="Pending",
        server_default=text("'Pending'"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    resume: Mapped["Resume"] = relationship(back_populates="scores")
    job: Mapped["Job"] = relationship(back_populates="scores")
