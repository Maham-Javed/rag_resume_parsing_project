import re
import uuid

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session
from supabase import Client

from app.core.security import AuthenticatedUser, require_candidate
from app.database.session import get_db
from app.database.supabase import get_admin_supabase
from app.models.resume import Resume
from app.repositories.resume_repository import ResumeRepository
from app.repositories.score_repository import ScoreRepository
from app.schemas.resume import ResumeResponse, ResumeStatusResponse
from app.schemas.score import ResumeResultResponse
from app.services.storage_service import delete_resume_pdf, upload_resume_pdf
from app.tasks.resume_processing import process_resume_task

router = APIRouter(prefix="/api/resumes", tags=["Resumes"])

MAX_RESUME_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB


def _sanitize_filename(filename: str) -> str:
    """Strip directory paths and unsafe characters from an uploaded filename."""
    base = filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    return cleaned or "resume.pdf"


def _to_resume_response(resume: Resume) -> ResumeResponse:
    """Serialize a Resume ORM model into a ResumeResponse API payload."""
    return ResumeResponse(
        id=str(resume.id),
        candidate_id=str(resume.candidate_id),
        file_path=resume.file_path,
        original_filename=resume.original_filename,
        raw_text=resume.raw_text,
        parsed_data=resume.parsed_data,
        processing_status=resume.processing_status,  # type: ignore[arg-type]
        uploaded_at=resume.uploaded_at,
    )


@router.post("/upload", response_model=ResumeResponse, status_code=status.HTTP_201_CREATED)
async def upload_resume(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    current_user: AuthenticatedUser = Depends(require_candidate),
    client: Client = Depends(get_admin_supabase),
    db: Session = Depends(get_db),
) -> ResumeResponse:
    """Upload a PDF resume to private storage and trigger background AI processing."""
    filename = file.filename or "resume.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF files (.pdf) are supported.",
        )

    if file.content_type and file.content_type not in (
        "application/pdf",
        "application/octet-stream",
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid file content type. Please upload a PDF file.",
        )

    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    if len(pdf_bytes) > MAX_RESUME_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File size exceeds the 10 MB limit.",
        )

    if not pdf_bytes.lstrip().startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is not a valid PDF document.",
        )

    safe_name = _sanitize_filename(filename)
    storage_path = f"{current_user.id}/{uuid.uuid4()}_{safe_name}"

    try:
        upload_resume_pdf(client, storage_path, pdf_bytes)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to upload resume to storage: {exc}",
        )

    try:
        resume = ResumeRepository.create(
            db,
            candidate_id=uuid.UUID(current_user.id),
            file_path=storage_path,
            original_filename=filename,
            processing_status="Pending",
        )
    except Exception as exc:
        # Clean up uploaded file if DB insert fails
        try:
            delete_resume_pdf(client, storage_path)
        except Exception:
            pass
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create resume record: {exc}",
        )

    background_tasks.add_task(process_resume_task, resume.id, storage_path)
    return _to_resume_response(resume)


@router.get("", response_model=list[ResumeResponse])
def list_candidate_resumes(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: AuthenticatedUser = Depends(require_candidate),
    db: Session = Depends(get_db),
) -> list[ResumeResponse]:
    """List resumes uploaded by the logged-in candidate with pagination."""
    resumes = ResumeRepository.list_by_candidate(
        db,
        uuid.UUID(current_user.id),
        limit=limit,
        offset=offset,
    )
    return [_to_resume_response(resume) for resume in resumes]


@router.get("/{resume_id}", response_model=ResumeResponse)
def get_resume(
    resume_id: uuid.UUID,
    current_user: AuthenticatedUser = Depends(require_candidate),
    db: Session = Depends(get_db),
) -> ResumeResponse:
    """Get details for a specific resume owned by the logged-in candidate."""
    resume = ResumeRepository.get_by_id(db, resume_id)
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found")

    if str(resume.candidate_id) != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this resume",
        )

    return _to_resume_response(resume)


@router.get("/{resume_id}/status", response_model=ResumeStatusResponse)
def get_resume_status(
    resume_id: uuid.UUID,
    current_user: AuthenticatedUser = Depends(require_candidate),
    db: Session = Depends(get_db),
) -> ResumeStatusResponse:
    """Check the processing status of a candidate's resume."""
    resume = ResumeRepository.get_by_id(db, resume_id)
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found")

    if str(resume.candidate_id) != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this resume status",
        )

    return ResumeStatusResponse(
        id=str(resume.id),
        processing_status=resume.processing_status,  # type: ignore[arg-type]
    )


@router.post("/{resume_id}/retry", response_model=ResumeStatusResponse)
def retry_resume_processing(
    resume_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    current_user: AuthenticatedUser = Depends(require_candidate),
    db: Session = Depends(get_db),
) -> ResumeStatusResponse:
    """Re-trigger background processing for a failed or pending resume."""
    resume = ResumeRepository.get_by_id(db, resume_id)
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found")

    if str(resume.candidate_id) != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to retry this resume",
        )

    ResumeRepository.update_status(db, resume_id, "Pending")
    background_tasks.add_task(process_resume_task, resume.id, resume.file_path)
    return ResumeStatusResponse(id=str(resume.id), processing_status="Pending")


@router.get("/{resume_id}/results", response_model=list[ResumeResultResponse])
def get_resume_results(
    resume_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: AuthenticatedUser = Depends(require_candidate),
    db: Session = Depends(get_db),
) -> list[ResumeResultResponse]:
    """Get job matching and evaluation results for a candidate's resume."""
    resume = ResumeRepository.get_by_id(db, resume_id)
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found")

    if str(resume.candidate_id) != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view results for this resume",
        )

    scores = ScoreRepository.list_for_resume(db, resume_id, limit=limit, offset=offset)

    results: list[ResumeResultResponse] = []
    for score in scores:
        job = score.job
        results.append(
            ResumeResultResponse(
                id=str(score.id),
                resume_id=str(score.resume_id),
                job_id=str(score.job_id),
                job_title=job.title if job else "Unknown Job",
                job_description=job.description if job else "",
                is_active=bool(job.is_active) if job else False,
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

    return results
