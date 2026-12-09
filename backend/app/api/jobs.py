from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status

from app.core.security import AuthenticatedUser, require_hr
from app.database.supabase import get_supabase_client
from app.schemas.job import JobCreate, JobResponse, JobUpdate
from app.schemas.score import JobCandidateResponse
from app.services.embedding_service import generate_job_embedding
from app.tasks.resume_processing import evaluate_job_against_existing_resumes

router = APIRouter(prefix="/api/jobs", tags=["Jobs"])


def _to_job_response(row: dict) -> JobResponse:
    """Convert a database row from public.jobs into a JobResponse API model."""
    return JobResponse(
        id=str(row["id"]),
        created_by=str(row["created_by"]),
        title=row["title"],
        description=row["description"],
        is_active=bool(row["is_active"]),
        has_embedding=row.get("embedding") is not None,
        created_at=row["created_at"],
    )


@router.post("", response_model=JobResponse, status_code=status.HTTP_201_CREATED)
def create_job(
    payload: JobCreate,
    background_tasks: BackgroundTasks,
    current_user: AuthenticatedUser = Depends(require_hr),
) -> JobResponse:
    """Create a new job posting and generate its Gemini embedding."""
    client = get_supabase_client(use_service_role=True)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Supabase client is not configured",
        )

    try:
        embedding = generate_job_embedding(payload.title, payload.description)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to generate job embedding: {exc}",
        )

    insert_data = {
        "created_by": current_user.id,
        "title": payload.title.strip(),
        "description": payload.description.strip(),
        "is_active": payload.is_active,
        "embedding": embedding,
    }

    try:
        response = client.table("jobs").insert(insert_data).execute()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to save job: {exc}",
        )

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Job creation returned no data",
        )

    created = response.data[0]
    if payload.is_active:
        background_tasks.add_task(
            evaluate_job_against_existing_resumes,
            str(created["id"]),
            created["title"],
            created["description"],
            embedding,
        )

    return _to_job_response(created)


@router.get("", response_model=list[JobResponse])
def list_hr_jobs(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: AuthenticatedUser = Depends(require_hr),
) -> list[JobResponse]:
    """List jobs created by the logged-in HR user with pagination."""
    client = get_supabase_client(use_service_role=True)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Supabase client is not configured",
        )

    response = (
        client.table("jobs")
        .select("id, created_by, title, description, is_active, embedding, created_at")
        .eq("created_by", current_user.id)
        .order("created_at", desc=True)
        .range(offset, offset + limit - 1)
        .execute()
    )

    return [_to_job_response(row) for row in (response.data or [])]


@router.get("/{job_id}", response_model=JobResponse)
def get_job(
    job_id: str,
    current_user: AuthenticatedUser = Depends(require_hr),
) -> JobResponse:
    """Get details for a specific job owned by the logged-in HR user."""
    client = get_supabase_client(use_service_role=True)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Supabase client is not configured",
        )

    response = (
        client.table("jobs")
        .select("id, created_by, title, description, is_active, embedding, created_at")
        .eq("id", job_id)
        .execute()
    )

    if not response.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    job = response.data[0]
    if str(job["created_by"]) != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this job",
        )

    return _to_job_response(job)


@router.patch("/{job_id}", response_model=JobResponse)
def update_job(
    job_id: str,
    payload: JobUpdate,
    current_user: AuthenticatedUser = Depends(require_hr),
) -> JobResponse:
    """Update a job posting and regenerate its embedding if title or description changed."""
    client = get_supabase_client(use_service_role=True)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Supabase client is not configured",
        )

    existing_resp = (
        client.table("jobs")
        .select("id, created_by, title, description, is_active, embedding, created_at")
        .eq("id", job_id)
        .execute()
    )
    if not existing_resp.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    existing = existing_resp.data[0]
    if str(existing["created_by"]) != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to update this job",
        )

    updates: dict = {}
    new_title = payload.title.strip() if payload.title is not None else existing["title"]
    new_description = (
        payload.description.strip() if payload.description is not None else existing["description"]
    )

    if payload.title is not None:
        updates["title"] = new_title
    if payload.description is not None:
        updates["description"] = new_description
    if payload.is_active is not None:
        updates["is_active"] = payload.is_active

    if payload.title is not None or payload.description is not None:
        try:
            updates["embedding"] = generate_job_embedding(new_title, new_description)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to regenerate job embedding: {exc}",
            )

    if not updates:
        return _to_job_response(existing)

    updated_resp = (
        client.table("jobs")
        .update(updates)
        .eq("id", job_id)
        .execute()
    )
    if not updated_resp.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update job",
        )

    return _to_job_response(updated_resp.data[0])


@router.get("/{job_id}/candidates", response_model=list[JobCandidateResponse])
def get_job_candidates(
    job_id: str,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: AuthenticatedUser = Depends(require_hr),
) -> list[JobCandidateResponse]:
    """Get ranked candidates evaluated against an HR user's job posting."""
    client = get_supabase_client(use_service_role=True)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Supabase client is not configured",
        )

    job_resp = (
        client.table("jobs")
        .select("id, created_by")
        .eq("id", job_id)
        .execute()
    )
    if not job_resp.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    if str(job_resp.data[0]["created_by"]) != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view candidates for this job",
        )

    scores_resp = (
        client.table("scores")
        .select(
            "id, resume_id, job_id, similarity_score, evaluation_score, strengths, weaknesses, "
            "verdict, explanation, status, created_at, "
            "resumes(candidate_id, original_filename, parsed_data, users(full_name, email))"
        )
        .eq("job_id", job_id)
        .order("evaluation_score", desc=True)
        .range(offset, offset + limit - 1)
        .execute()
    )

    candidates: list[JobCandidateResponse] = []
    for row in scores_resp.data or []:
        resume_info = row.get("resumes") or {}
        user_info = resume_info.get("users") or {}
        candidates.append(
            JobCandidateResponse(
                id=str(row["id"]),
                resume_id=str(row["resume_id"]),
                job_id=str(row["job_id"]),
                candidate_id=str(resume_info.get("candidate_id", "")),
                candidate_name=user_info.get("full_name", "Candidate"),
                candidate_email=user_info.get("email", ""),
                original_filename=resume_info.get("original_filename", ""),
                parsed_data=resume_info.get("parsed_data"),
                similarity_score=row.get("similarity_score"),
                evaluation_score=row.get("evaluation_score"),
                strengths=list(row.get("strengths") or []),
                weaknesses=list(row.get("weaknesses") or []),
                verdict=row.get("verdict"),
                explanation=row.get("explanation"),
                status=row["status"],
                created_at=row["created_at"],
            )
        )

    return candidates
