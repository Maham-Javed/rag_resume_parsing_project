from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel

ProcessingStatus = Literal["Pending", "Processing", "Completed", "Failed"]


class ResumeResponse(BaseModel):
    """Serialized resume record returned by the API."""

    id: str
    candidate_id: str
    file_path: str
    original_filename: str
    raw_text: Optional[str] = None
    parsed_data: Optional[dict[str, Any]] = None
    processing_status: ProcessingStatus
    uploaded_at: datetime


class ResumeStatusResponse(BaseModel):
    """Lightweight processing status response for polling."""

    id: str
    processing_status: ProcessingStatus
