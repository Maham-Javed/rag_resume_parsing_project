from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class JobCreate(BaseModel):
    """Request payload for creating a new job posting."""

    title: str = Field(..., min_length=2, max_length=200)
    description: str = Field(..., min_length=10)
    is_active: bool = True


class JobUpdate(BaseModel):
    """Request payload for updating an existing job posting."""

    title: Optional[str] = Field(default=None, min_length=2, max_length=200)
    description: Optional[str] = Field(default=None, min_length=10)
    is_active: Optional[bool] = None


class JobResponse(BaseModel):
    """Serialized job posting returned by the API."""

    id: str
    created_by: str
    title: str
    description: str
    is_active: bool
    has_embedding: bool = False
    created_at: datetime
