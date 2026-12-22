import json
import logging
from typing import Type, TypeVar

from langchain_core.prompts import ChatPromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel

from app.core.config import get_settings
from app.schemas.score import CandidateEvaluation, ParsedResume

logger = logging.getLogger(__name__)

# Primary + fallback models so transient 503 spikes on one model don't fail the pipeline
GEMINI_CHAT_MODELS = ("gemini-3.5-flash-lite", "gemini-3.5-flash")

T = TypeVar("T", bound=BaseModel)


def _get_chat_model(model_name: str) -> ChatGoogleGenerativeAI:
    """Create a LangChain ChatGoogleGenerativeAI instance for the specified Gemini model."""
    settings = get_settings()
    if not settings.gemini_api_key:
        raise ValueError("GEMINI_API_KEY is not configured.")
    return ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=settings.gemini_api_key,
    )


def _invoke_structured_with_fallback(
    prompt: ChatPromptTemplate,
    schema: Type[T],
    variables: dict,
) -> T:
    """Invoke a LangChain structured-output chain across fallback Gemini models."""
    last_error: Exception | None = None
    for model_name in GEMINI_CHAT_MODELS:
        try:
            llm = _get_chat_model(model_name).with_structured_output(schema)
            chain = prompt | llm
            return chain.invoke(variables)
        except Exception as exc:
            last_error = exc
            logger.warning(
                "Gemini model %s failed (%s); trying fallback if available.",
                model_name,
                exc,
            )

    assert last_error is not None
    raise last_error


def parse_resume_with_gemini(raw_text: str) -> dict:
    """Parse raw resume text into a structured JSON dict using LangChain + Gemini."""
    prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                "You are an accurate resume parser. Extract only information explicitly present "
                "in the resume text. Do not invent or assume missing details. Leave missing "
                "string fields as empty strings, missing lists as empty lists, and missing "
                "years_of_experience as 0.",
            ),
            (
                "human",
                "Parse the following resume text into the structured schema:\n\n{resume_text}",
            ),
        ]
    )

    parsed = _invoke_structured_with_fallback(
        prompt,
        ParsedResume,
        {"resume_text": raw_text},
    )
    return parsed.model_dump()


def evaluate_candidate_with_gemini(
    parsed_resume: dict,
    job_title: str,
    job_description: str,
    similarity_score: float,
) -> CandidateEvaluation:
    """Evaluate a parsed resume against a job posting using LangChain + Gemini."""
    prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                "You are an objective technical recruiter assistant providing decision support. "
                "Evaluate the candidate strictly on job-related qualifications, skills, "
                "experience, and requirements evidenced in the parsed resume versus the job "
                "description. Do not consider protected or irrelevant personal characteristics. "
                "Base your evaluation_score (0 to 100), strengths, weaknesses, "
                "missing_requirements, verdict ('Strong Match', 'Potential Match', or "
                "'Low Match'), and explanation on concrete evidence.",
            ),
            (
                "human",
                "Job Title: {job_title}\n\n"
                "Job Description & Requirements:\n{job_description}\n\n"
                "Semantic Similarity Score (0-1): {similarity_score:.4f}\n\n"
                "Parsed Candidate Resume (JSON):\n{parsed_resume_json}",
            ),
        ]
    )

    return _invoke_structured_with_fallback(
        prompt,
        CandidateEvaluation,
        {
            "job_title": job_title,
            "job_description": job_description,
            "similarity_score": similarity_score,
            "parsed_resume_json": json.dumps(parsed_resume, ensure_ascii=False),
        },
    )
