from typing import Literal

from pydantic import BaseModel, Field


class SignUpRequest(BaseModel):
    """Payload for creating a new user account without email confirmation."""

    email: str = Field(..., min_length=5)
    password: str = Field(..., min_length=6)
    full_name: str = Field(..., min_length=1, max_length=120)
    role: Literal["HR", "Candidate"] = "Candidate"


class SignUpResponse(BaseModel):
    """Response returned after creating a new Supabase Auth account."""

    id: str
    email: str
