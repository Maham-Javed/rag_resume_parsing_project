import json
import logging
import math
from concurrent.futures import ThreadPoolExecutor, as_completed

from supabase import Client

from app.database.supabase import get_supabase_client
from app.services.embedding_service import generate_resume_embedding
from app.services.gemini_service import (
    evaluate_candidate_with_gemini,
    parse_resume_with_gemini,
)
from app.services.matching_service import find_matching_active_jobs
from app.services.pdf_service import extract_text_from_pdf

logger = logging.getLogger(__name__)


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two equal-length embedding vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _parse_embedding(raw_embedding: object) -> list[float]:
    """Normalize pgvector embedding returned by PostgREST (list or JSON string)."""
    if isinstance(raw_embedding, list):
        return [float(x) for x in raw_embedding]
    if isinstance(raw_embedding, str):
        return [float(x) for x in json.loads(raw_embedding)]
    return []


def _evaluate_and_save_score(
    client: Client,
    resume_id: str,
    parsed_data: dict,
    job_id: str,
    job_title: str,
    job_description: str,
    similarity_score: float,
) -> None:
    """Evaluate a single resume-job pair with Gemini and upsert the result into scores."""
    try:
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

        score_record = {
            "resume_id": resume_id,
            "job_id": job_id,
            "similarity_score": similarity_score,
            "evaluation_score": float(evaluation.evaluation_score),
            "strengths": evaluation.strengths,
            "weaknesses": evaluation.weaknesses,
            "verdict": evaluation.verdict,
            "explanation": explanation,
            "status": "Completed",
        }
        client.table("scores").upsert(
            score_record, on_conflict="resume_id,job_id"
        ).execute()
    except Exception as exc:
        logger.exception(
            "Evaluation failed for resume %s and job %s: %s",
            resume_id,
            job_id,
            exc,
        )
        try:
            client.table("scores").upsert(
                {
                    "resume_id": resume_id,
                    "job_id": job_id,
                    "similarity_score": similarity_score,
                    "status": "Failed",
                },
                on_conflict="resume_id,job_id",
            ).execute()
        except Exception:
            logger.exception(
                "Failed to record Failed status for resume %s job %s",
                resume_id,
                job_id,
            )


def process_resume_task(resume_id: str, file_path: str) -> None:
    """Background pipeline: extract PDF text, parse resume, embed, match active jobs, and evaluate."""
    client = get_supabase_client(use_service_role=True)
    if client is None:
        logger.error("Supabase client not configured; cannot process resume %s", resume_id)
        return

    try:
        client.table("resumes").update({"processing_status": "Processing"}).eq(
            "id", resume_id
        ).execute()

        # 1. Extract text from PDF and persist immediately
        pdf_bytes = client.storage.from_("resumes").download(file_path)
        raw_text = extract_text_from_pdf(pdf_bytes)
        client.table("resumes").update({"raw_text": raw_text}).eq("id", resume_id).execute()

        # 2. Structured resume parsing with LangChain + Gemini
        parsed_data = parse_resume_with_gemini(raw_text)

        # 3. Generate resume embedding
        resume_embedding = generate_resume_embedding(raw_text)

        client.table("resumes").update(
            {
                "parsed_data": parsed_data,
                "embedding": resume_embedding,
            }
        ).eq("id", resume_id).execute()

        # 4. Match against all active jobs using pgvector RPC
        matching_jobs = find_matching_active_jobs(client, resume_embedding)

        # 5. Evaluate candidate against each active job using bounded concurrency
        if matching_jobs:
            with ThreadPoolExecutor(max_workers=3) as pool:
                futures = [
                    pool.submit(
                        _evaluate_and_save_score,
                        client,
                        resume_id,
                        parsed_data,
                        str(job["job_id"]),
                        job["title"],
                        job["description"],
                        float(job.get("similarity_score") or 0.0),
                    )
                    for job in matching_jobs
                ]
                for future in as_completed(futures):
                    future.result()

        client.table("resumes").update({"processing_status": "Completed"}).eq(
            "id", resume_id
        ).execute()
    except Exception as exc:
        logger.exception("Resume processing failed for %s: %s", resume_id, exc)
        try:
            client.table("resumes").update({"processing_status": "Failed"}).eq(
                "id", resume_id
            ).execute()
        except Exception:
            logger.exception("Failed to mark resume %s as Failed", resume_id)


def evaluate_job_against_existing_resumes(
    job_id: str,
    job_title: str,
    job_description: str,
    job_embedding: list[float],
) -> None:
    """Background task to evaluate existing completed resumes when HR posts or activates a job."""
    client = get_supabase_client(use_service_role=True)
    if client is None:
        logger.error("Supabase client not configured; cannot evaluate job %s", job_id)
        return

    try:
        resumes_resp = (
            client.table("resumes")
            .select("id, parsed_data, embedding")
            .eq("processing_status", "Completed")
            .execute()
        )
        tasks = []
        for resume in resumes_resp.data or []:
            parsed_data = resume.get("parsed_data")
            raw_embedding = resume.get("embedding")
            if not parsed_data or not raw_embedding:
                continue

            resume_vec = _parse_embedding(raw_embedding)
            similarity = _cosine_similarity(resume_vec, job_embedding)
            tasks.append((str(resume["id"]), parsed_data, similarity))

        if tasks:
            with ThreadPoolExecutor(max_workers=3) as pool:
                futures = [
                    pool.submit(
                        _evaluate_and_save_score,
                        client,
                        res_id,
                        parsed_data,
                        job_id,
                        job_title,
                        job_description,
                        similarity,
                    )
                    for res_id, parsed_data, similarity in tasks
                ]
                for future in as_completed(futures):
                    future.result()
    except Exception as exc:
        logger.exception("Failed evaluating existing resumes for job %s: %s", job_id, exc)
