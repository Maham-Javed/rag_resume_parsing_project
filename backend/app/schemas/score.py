from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

VerdictType = Literal["Strong Match", "Potential Match", "Low Match"]
ScoreStatus = Literal["Pending", "Completed", "Failed"]


class WorkExperienceItem(BaseModel):
    """Single work experience entry extracted from a candidate's resume."""

    role: str = ""
    company: str = ""
    duration: str = ""
    highlights: list[str] = Field(default_factory=list)


class EducationItem(BaseModel):
    """Single education record extracted from a candidate's resume."""

    degree: str = ""
    institution: str = ""
    year: str = ""


class ProjectItem(BaseModel):
    """Single project entry extracted from a candidate's resume."""

    name: str = ""
    description: str = ""
    technologies: list[str] = Field(default_factory=list)


class ParsedResume(BaseModel):
    """Structured resume representation extracted via LangChain + Gemini."""

    full_name: str = ""
    email: str = ""
    phone_number: str = ""
    professional_summary: str = ""
    technical_skills: list[str] = Field(default_factory=list)
    soft_skills: list[str] = Field(default_factory=list)
    work_experience: list[WorkExperienceItem] = Field(default_factory=list)
    education: list[EducationItem] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    projects: list[ProjectItem] = Field(default_factory=list)
    years_of_experience: float = 0.0


class CandidateEvaluation(BaseModel):
    """Structured AI evaluation of a candidate against a single job posting."""

    evaluation_score: float = Field(..., ge=0, le=100)
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    missing_requirements: list[str] = Field(default_factory=list)
    verdict: VerdictType
    explanation: str


class ResumeResultResponse(BaseModel):
    """Candidate-facing matching result for one active job."""

    id: str
    resume_id: str
    job_id: str
    job_title: str
    job_description: str
    is_active: bool
    similarity_score: Optional[float] = None
    evaluation_score: Optional[float] = None
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    verdict: Optional[VerdictType] = None
    explanation: Optional[str] = None
    status: ScoreStatus
    created_at: datetime


class JobCandidateResponse(BaseModel):
    """HR-facing ranked candidate evaluation for a specific job."""

    id: str
    resume_id: str
    job_id: str
    candidate_id: str
    candidate_name: str
    candidate_email: str
    original_filename: str
    parsed_data: Optional[dict[str, Any]] = None
    similarity_score: Optional[float] = None
    evaluation_score: Optional[float] = None
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    verdict: Optional[VerdictType] = None
    explanation: Optional[str] = None
    status: ScoreStatus
    created_at: datetime
