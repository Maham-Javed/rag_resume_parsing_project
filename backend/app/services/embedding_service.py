from langchain_google_genai import GoogleGenerativeAIEmbeddings

from app.core.config import get_settings

EMBEDDING_MODEL = "models/gemini-embedding-001"
EMBEDDING_DIMENSIONS = 768


def _get_embeddings_client() -> GoogleGenerativeAIEmbeddings:
    """Initialize the LangChain Google Gemini embeddings client using GEMINI_API_KEY."""
    settings = get_settings()
    if not settings.gemini_api_key:
        raise ValueError("GEMINI_API_KEY is not configured.")
    return GoogleGenerativeAIEmbeddings(
        model=EMBEDDING_MODEL,
        google_api_key=settings.gemini_api_key,
    )


def generate_job_embedding(title: str, description: str) -> list[float]:
    """Generate a 768-dimensional Gemini embedding for a job posting."""
    client = _get_embeddings_client()
    text = f"Job Title: {title.strip()}\n\nJob Description:\n{description.strip()}"
    return client.embed_query(
        text,
        task_type="RETRIEVAL_DOCUMENT",
        title=title.strip(),
        output_dimensionality=EMBEDDING_DIMENSIONS,
    )


def generate_resume_embedding(resume_text: str) -> list[float]:
    """Generate a 768-dimensional Gemini embedding for resume text."""
    client = _get_embeddings_client()
    return client.embed_query(
        resume_text.strip(),
        task_type="RETRIEVAL_QUERY",
        output_dimensionality=EMBEDDING_DIMENSIONS,
    )
