import logging
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from app.database.session import session_scope
from app.database.supabase import get_supabase_client
from app.repositories.resume_repository import ResumeRepository
from app.repositories.score_repository import ScoreRepository
from app.services.embedding_service import generate_resume_embedding
from app.services.gemini_service import (
    evaluate_candidate_with_gemini,
    parse_resume_with_gemini,
)
from app.services.matching_service import find_matching_active_jobs
from app.services.pdf_service import extract_text_from_pdf
from app.services.storage_service import download_resume_pdf

logger = logging.getLogger(__name__)

MAX_EVALUATION_WORKERS = 3


def _evaluate_and_save_score(
    resume_id: uuid.UUID,
    parsed_data: dict[str, Any],
    job_id: uuid.UUID,
    job_title: str,
    job_description: str,
    similarity_score: float,
) -> None:
    """Evaluate one resume-job pair with Gemini and upsert the result via a dedicated session."""
    try:
        # Execute external Gemini call outside any open DB transaction
        evaluation = evaluate_candidate_with_gemini(
            parsed_resume=parsed_data,
            job_title=job_title,
            job_description=job_description,
            similarity_score=similarity_score,
        )

        explanation = evaluation.explanation.strip()
        if evaluation.missing_requirements:
            missing_str = ", ".join(evaluation.missing_requirements)
            explanation = f"{explanation}\n\nMissing Requirements: {missing_str}"

        with session_scope() as db:
            ScoreRepository.upsert_completed(
                db,
                resume_id=resume_id,
                job_id=job_id,
                similarity_score=similarity_score,
                evaluation_score=float(evaluation.evaluation_score),
                strengths=evaluation.strengths,
                weaknesses=evaluation.weaknesses,
                verdict=evaluation.verdict,
                explanation=explanation,
            )
    except Exception as exc:
        logger.exception(
            "Evaluation failed for resume %s and job %s: %s",
            resume_id,
            job_id,
            exc,
        )
        try:
            with session_scope() as db:
                ScoreRepository.upsert_failed(
                    db,
                    resume_id=resume_id,
                    job_id=job_id,
                    similarity_score=similarity_score,
                )
        except Exception:
            logger.exception(
                "Failed to record Failed status for resume %s job %s",
                resume_id,
                job_id,
            )


def process_resume_task(resume_id: uuid.UUID | str, file_path: str) -> None:
    """Background pipeline: extract PDF, parse, embed, match active jobs, and evaluate."""
    resume_uuid = uuid.UUID(str(resume_id))
    storage_client = get_supabase_client(use_service_role=True)
    if storage_client is None:
        logger.error(
            "Supabase storage client not configured; cannot process resume %s",
            resume_uuid,
        )
        return

    try:
        with session_scope() as db:
            ResumeRepository.update_status(db, resume_uuid, "Processing")

        # 1. Download PDF from private Storage, extract text, and persist early
        pdf_bytes = download_resume_pdf(storage_client, file_path)
        raw_text = extract_text_from_pdf(pdf_bytes)
        with session_scope() as db:
            ResumeRepository.update_raw_text(db, resume_uuid, raw_text)

        # 2. Structured resume parsing + 768-dim embedding (outside DB transaction)
        parsed_data = parse_resume_with_gemini(raw_text)
        resume_embedding = generate_resume_embedding(raw_text)

        # 3. Persist parsed data + embedding and fetch active jobs ranked by pgvector similarity
        with session_scope() as db:
            ResumeRepository.update_parsed_and_embedding(
                db,
                resume_uuid,
                parsed_data=parsed_data,
                embedding=resume_embedding,
            )
            matching_jobs = [
                (job.id, job.title, job.description, similarity)
                for job, similarity in find_matching_active_jobs(db, resume_embedding)
            ]

        # 4. Evaluate candidate against each active job using bounded concurrency
        if matching_jobs:
            with ThreadPoolExecutor(max_workers=MAX_EVALUATION_WORKERS) as pool:
                futures = [
                    pool.submit(
                        _evaluate_and_save_score,
                        resume_uuid,
                        parsed_data,
                        job_id,
                        job_title,
                        job_description,
                        similarity,
                    )
                    for job_id, job_title, job_description, similarity in matching_jobs
                ]
                for future in as_completed(futures):
                    future.result()

        with session_scope() as db:
            ResumeRepository.update_status(db, resume_uuid, "Completed")
    except Exception as exc:
        logger.exception("Resume processing failed for %s: %s", resume_uuid, exc)
        try:
            with session_scope() as db:
                ResumeRepository.update_status(db, resume_uuid, "Failed")
        except Exception:
            logger.exception("Failed to mark resume %s as Failed", resume_uuid)


def evaluate_job_against_existing_resumes(
    job_id: uuid.UUID | str,
    job_title: str,
    job_description: str,
    job_embedding: list[float],
) -> None:
    """Evaluate existing completed resumes when HR posts or updates an active job."""
    job_uuid = uuid.UUID(str(job_id))

    try:
        with session_scope() as db:
            tasks = ResumeRepository.find_completed_resumes_for_job(db, job_embedding)

        if tasks:
            with ThreadPoolExecutor(max_workers=MAX_EVALUATION_WORKERS) as pool:
                futures = [
                    pool.submit(
                        _evaluate_and_save_score,
                        res_id,
                        parsed_data,
                        job_uuid,
                        job_title,
                        job_description,
                        similarity,
                    )
                    for res_id, parsed_data, similarity in tasks
                ]
                for future in as_completed(futures):
                    future.result()
    except Exception as exc:
        logger.exception("Failed evaluating existing resumes for job %s: %s", job_uuid, exc)
