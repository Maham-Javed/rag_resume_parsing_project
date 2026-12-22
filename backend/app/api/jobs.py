import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedUser, require_hr
from app.database.session import get_db
from app.models.job import Job
from app.repositories.job_repository import JobRepository
from app.repositories.score_repository import ScoreRepository
from app.schemas.job import JobCreate, JobResponse, JobUpdate
from app.schemas.score import JobCandidateResponse
from app.services.embedding_service import generate_job_embedding
from app.tasks.resume_processing import evaluate_job_against_existing_resumes

router = APIRouter(prefix="/api/jobs", tags=["Jobs"])


def _to_job_response(job: Job) -> JobResponse:
    """Serialize a Job ORM model into a JobResponse API payload."""
    return JobResponse(
        id=str(job.id),
        created_by=str(job.created_by),
        title=job.title,
        description=job.description,
        is_active=bool(job.is_active),
        has_embedding=job.embedding is not None,
        created_at=job.created_at,
    )


@router.post("", response_model=JobResponse, status_code=status.HTTP_201_CREATED)
def create_job(
    payload: JobCreate,
    background_tasks: BackgroundTasks,
    current_user: AuthenticatedUser = Depends(require_hr),
    db: Session = Depends(get_db),
) -> JobResponse:
    """Create a new job posting, generate its Gemini embedding, and score existing resumes."""
    clean_title = payload.title.strip()
    clean_description = payload.description.strip()

    try:
        embedding = generate_job_embedding(clean_title, clean_description)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to generate job embedding: {exc}",
        )

    job = JobRepository.create(
        db,
        created_by=uuid.UUID(current_user.id),
        title=clean_title,
        description=clean_description,
        is_active=payload.is_active,
        embedding=embedding,
    )

    if job.is_active:
        background_tasks.add_task(
            evaluate_job_against_existing_resumes,
            job.id,
            job.title,
            job.description,
            embedding,
        )

    return _to_job_response(job)


@router.get("", response_model=list[JobResponse])
def list_hr_jobs(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: AuthenticatedUser = Depends(require_hr),
    db: Session = Depends(get_db),
) -> list[JobResponse]:
    """List jobs created by the logged-in HR user with pagination."""
    jobs = JobRepository.list_by_creator(
        db,
        uuid.UUID(current_user.id),
        limit=limit,
        offset=offset,
    )
    return [_to_job_response(job) for job in jobs]


@router.get("/{job_id}", response_model=JobResponse)
def get_job(
    job_id: uuid.UUID,
    current_user: AuthenticatedUser = Depends(require_hr),
    db: Session = Depends(get_db),
) -> JobResponse:
    """Get details for a specific job owned by the logged-in HR user."""
    job = JobRepository.get_by_id(db, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    if str(job.created_by) != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this job",
        )

    return _to_job_response(job)


@router.patch("/{job_id}", response_model=JobResponse)
def update_job(
    job_id: uuid.UUID,
    payload: JobUpdate,
    background_tasks: BackgroundTasks,
    current_user: AuthenticatedUser = Depends(require_hr),
    db: Session = Depends(get_db),
) -> JobResponse:
    """Update a job posting, regenerate embedding if needed, and re-score resumes when active."""
    existing = JobRepository.get_by_id(db, job_id)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    if str(existing.created_by) != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to update this job",
        )

    was_active = bool(existing.is_active)
    content_changed = payload.title is not None or payload.description is not None

    new_title = payload.title.strip() if payload.title is not None else existing.title
    new_description = (
        payload.description.strip() if payload.description is not None else existing.description
    )
    new_embedding: list[float] | None = None

    if content_changed:
        try:
            new_embedding = generate_job_embedding(new_title, new_description)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to regenerate job embedding: {exc}",
            )

    if not content_changed and payload.is_active is None:
        return _to_job_response(existing)

    updated = JobRepository.update(
        db,
        existing,
        title=new_title if payload.title is not None else None,
        description=new_description if payload.description is not None else None,
        is_active=payload.is_active,
        embedding=new_embedding,
    )

    just_activated = not was_active and bool(updated.is_active)
    if updated.is_active and (content_changed or just_activated) and updated.embedding is not None:
        embedding_vec = [float(x) for x in updated.embedding]
        background_tasks.add_task(
            evaluate_job_against_existing_resumes,
            updated.id,
            updated.title,
            updated.description,
            embedding_vec,
        )

    return _to_job_response(updated)


@router.get("/{job_id}/candidates", response_model=list[JobCandidateResponse])
def get_job_candidates(
    job_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: AuthenticatedUser = Depends(require_hr),
    db: Session = Depends(get_db),
) -> list[JobCandidateResponse]:
    """Get ranked candidates evaluated against an HR user's job posting."""
    job = JobRepository.get_by_id(db, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    if str(job.created_by) != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view candidates for this job",
        )

    scores = ScoreRepository.list_for_job(db, job_id, limit=limit, offset=offset)

    candidates: list[JobCandidateResponse] = []
    for score in scores:
        resume = score.resume
        candidate = resume.candidate if resume else None
        candidates.append(
            JobCandidateResponse(
                id=str(score.id),
                resume_id=str(score.resume_id),
                job_id=str(score.job_id),
                candidate_id=str(resume.candidate_id) if resume else "",
                candidate_name=candidate.full_name if candidate else "Candidate",
                candidate_email=candidate.email if candidate else "",
                original_filename=resume.original_filename if resume else "",
                parsed_data=resume.parsed_data if resume else None,
                similarity_score=score.similarity_score,
                evaluation_score=score.evaluation_score,
                strengths=list(score.strengths or []),
                weaknesses=list(score.weaknesses or []),
                verdict=score.verdict,  # type: ignore[arg-type]
                explanation=score.explanation,
                status=score.status,  # type: ignore[arg-type]
                created_at=score.created_at,
            )
        )

    return candidates
