import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.score import Score
    from app.models.user import User

EMBEDDING_DIMENSIONS = 768


class Resume(Base):
    """Candidate PDF resume metadata, extracted text, structured JSON, and embedding."""

    __tablename__ = "resumes"
    __table_args__ = (
        CheckConstraint(
            "processing_status IN ('Pending', 'Processing', 'Completed', 'Failed')",
            name="resumes_processing_status_check",
        ),
        Index("idx_resumes_candidate_id", "candidate_id"),
        Index("idx_resumes_status", "processing_status"),
        Index(
            "idx_resumes_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    parsed_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(EMBEDDING_DIMENSIONS),
        nullable=True,
    )
    processing_status: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="Pending",
        server_default=text("'Pending'"),
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    candidate: Mapped["User"] = relationship(back_populates="resumes")
    scores: Mapped[list["Score"]] = relationship(
        back_populates="resume",
        cascade="all, delete-orphan",
    )
