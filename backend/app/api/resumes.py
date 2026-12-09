import re
import uuid
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile, status

from app.core.security import AuthenticatedUser, require_candidate
from app.database.supabase import get_supabase_client
from app.schemas.resume import ResumeResponse, ResumeStatusResponse
from app.schemas.score import ResumeResultResponse
from app.tasks.resume_processing import process_resume_task

router = APIRouter(prefix="/api/resumes", tags=["Resumes"])

MAX_RESUME_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB


def _sanitize_filename(filename: str) -> str:
    """Strip directory paths and unsafe characters from an uploaded filename."""
    base = filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    return cleaned or "resume.pdf"


def _to_resume_response(row: dict) -> ResumeResponse:
    """Convert a database row from public.resumes into a ResumeResponse API model."""
    return ResumeResponse(
        id=str(row["id"]),
        candidate_id=str(row["candidate_id"]),
        file_path=row["file_path"],
        original_filename=row["original_filename"],
        raw_text=row.get("raw_text"),
        parsed_data=row.get("parsed_data"),
        processing_status=row["processing_status"],
        uploaded_at=row["uploaded_at"],
    )


@router.post("/upload", response_model=ResumeResponse, status_code=status.HTTP_201_CREATED)
async def upload_resume(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    current_user: AuthenticatedUser = Depends(require_candidate),
) -> ResumeResponse:
    """Upload a PDF resume to private storage and trigger background processing."""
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

    client = get_supabase_client(use_service_role=True)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Supabase client is not configured",
        )

    safe_name = _sanitize_filename(filename)
    storage_path = f"{current_user.id}/{uuid.uuid4()}_{safe_name}"

    try:
        client.storage.from_("resumes").upload(
            path=storage_path,
            file=pdf_bytes,
            file_options={"content-type": "application/pdf"},
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to upload resume to storage: {exc}",
        )

    insert_data = {
        "candidate_id": current_user.id,
        "file_path": storage_path,
        "original_filename": filename,
        "processing_status": "Pending",
    }

    try:
        response = client.table("resumes").insert(insert_data).execute()
    except Exception as exc:
        # Clean up uploaded file if DB insert fails
        try:
            client.storage.from_("resumes").remove([storage_path])
        except Exception:
            pass
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create resume record: {exc}",
        )

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Resume creation returned no data",
        )

    resume_row = response.data[0]
    background_tasks.add_task(process_resume_task, str(resume_row["id"]), storage_path)
    return _to_resume_response(resume_row)


@router.get("", response_model=list[ResumeResponse])
def list_candidate_resumes(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: AuthenticatedUser = Depends(require_candidate),
) -> list[ResumeResponse]:
    """List resumes uploaded by the logged-in candidate with pagination."""
    client = get_supabase_client(use_service_role=True)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Supabase client is not configured",
        )

    response = (
        client.table("resumes")
        .select(
            "id, candidate_id, file_path, original_filename, raw_text, parsed_data, processing_status, uploaded_at"
        )
        .eq("candidate_id", current_user.id)
        .order("uploaded_at", desc=True)
        .range(offset, offset + limit - 1)
        .execute()
    )

    return [_to_resume_response(row) for row in (response.data or [])]


@router.get("/{resume_id}", response_model=ResumeResponse)
def get_resume(
    resume_id: str,
    current_user: AuthenticatedUser = Depends(require_candidate),
) -> ResumeResponse:
    """Get details for a specific resume owned by the logged-in candidate."""
    client = get_supabase_client(use_service_role=True)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Supabase client is not configured",
        )

    response = (
        client.table("resumes")
        .select(
            "id, candidate_id, file_path, original_filename, raw_text, parsed_data, processing_status, uploaded_at"
        )
        .eq("id", resume_id)
        .execute()
    )

    if not response.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found")

    resume = response.data[0]
    if str(resume["candidate_id"]) != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this resume",
        )

    return _to_resume_response(resume)


@router.get("/{resume_id}/status", response_model=ResumeStatusResponse)
def get_resume_status(
    resume_id: str,
    current_user: AuthenticatedUser = Depends(require_candidate),
) -> ResumeStatusResponse:
    """Check the processing status of a candidate's resume."""
    client = get_supabase_client(use_service_role=True)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Supabase client is not configured",
        )

    response = (
        client.table("resumes")
        .select("id, candidate_id, processing_status")
        .eq("id", resume_id)
        .execute()
    )

    if not response.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found")

    resume = response.data[0]
    if str(resume["candidate_id"]) != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this resume status",
        )

    return ResumeStatusResponse(
        id=str(resume["id"]),
        processing_status=resume["processing_status"],
    )


@router.post("/{resume_id}/retry", response_model=ResumeStatusResponse)
def retry_resume_processing(
    resume_id: str,
    background_tasks: BackgroundTasks,
    current_user: AuthenticatedUser = Depends(require_candidate),
) -> ResumeStatusResponse:
    """Re-trigger background processing for a failed or pending resume."""
    client = get_supabase_client(use_service_role=True)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Supabase client is not configured",
        )

    response = (
        client.table("resumes")
        .select("id, candidate_id, file_path, processing_status")
        .eq("id", resume_id)
        .execute()
    )
    if not response.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found")

    resume = response.data[0]
    if str(resume["candidate_id"]) != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to retry this resume",
        )

    client.table("resumes").update({"processing_status": "Pending"}).eq("id", resume_id).execute()
    background_tasks.add_task(process_resume_task, resume_id, resume["file_path"])
    return ResumeStatusResponse(id=resume_id, processing_status="Pending")


@router.get("/{resume_id}/results", response_model=list[ResumeResultResponse])
def get_resume_results(
    resume_id: str,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: AuthenticatedUser = Depends(require_candidate),
) -> list[ResumeResultResponse]:
    """Get job matching and evaluation results for a candidate's resume."""
    client = get_supabase_client(use_service_role=True)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Supabase client is not configured",
        )

    resume_resp = (
        client.table("resumes")
        .select("id, candidate_id")
        .eq("id", resume_id)
        .execute()
    )
    if not resume_resp.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found")

    if str(resume_resp.data[0]["candidate_id"]) != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view results for this resume",
        )

    scores_resp = (
        client.table("scores")
        .select(
            "id, resume_id, job_id, similarity_score, evaluation_score, strengths, weaknesses, "
            "verdict, explanation, status, created_at, jobs(title, description, is_active)"
        )
        .eq("resume_id", resume_id)
        .order("evaluation_score", desc=True)
        .range(offset, offset + limit - 1)
        .execute()
    )

    results: list[ResumeResultResponse] = []
    for row in scores_resp.data or []:
        job_info = row.get("jobs") or {}
        results.append(
            ResumeResultResponse(
                id=str(row["id"]),
                resume_id=str(row["resume_id"]),
                job_id=str(row["job_id"]),
                job_title=job_info.get("title", "Unknown Job"),
                job_description=job_info.get("description", ""),
                is_active=bool(job_info.get("is_active", False)),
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

    return results
