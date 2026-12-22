import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import BackgroundTasks, HTTPException

from app.api import health as health_api
from app.api import jobs as jobs_api
from app.api import resumes as resumes_api
from app.core.security import AuthenticatedUser
from app.main import create_app
from app.schemas.job import JobCreate, JobUpdate


def test_app_registers_all_expected_routes():
    app = create_app()
    paths = app.openapi()["paths"]
    expected = {
        "/health",
        "/api/auth/signup",
        "/api/auth/me",
        "/api/jobs",
        "/api/jobs/{job_id}",
        "/api/jobs/{job_id}/candidates",
        "/api/resumes/upload",
        "/api/resumes",
        "/api/resumes/{resume_id}",
        "/api/resumes/{resume_id}/status",
        "/api/resumes/{resume_id}/retry",
        "/api/resumes/{resume_id}/results",
    }
    assert expected.issubset(paths.keys())


def test_health_endpoint_reports_ok_and_degraded(monkeypatch):
    monkeypatch.setattr(
        health_api,
        "check_database_connection",
        lambda: {"connected": True, "alembic_revision": "0001_initial_schema"},
    )
    monkeypatch.setattr(
        health_api,
        "check_supabase_connection",
        lambda: {"connected": True, "url": "https://example.supabase.co"},
    )

    ok_body = health_api.health_check()
    assert ok_body["status"] == "ok"
    assert ok_body["database"]["alembic_revision"] == "0001_initial_schema"
    assert ok_body["supabase"]["connected"] is True

    monkeypatch.setattr(
        health_api,
        "check_database_connection",
        lambda: {"connected": False, "reason": "DATABASE_URL is not configured."},
    )
    degraded_body = health_api.health_check()
    assert degraded_body["status"] == "degraded"


def test_create_and_update_job_schedules_background_scoring(monkeypatch):
    hr_id = uuid.uuid4()
    job_id = uuid.uuid4()
    hr_user = AuthenticatedUser(
        id=str(hr_id),
        email="hr@example.com",
        full_name="HR Manager",
        role="HR",
    )
    now = datetime.now(timezone.utc)
    fake_job = SimpleNamespace(
        id=job_id,
        created_by=hr_id,
        title="Backend Engineer",
        description="Build FastAPI + SQLAlchemy microservices.",
        is_active=True,
        embedding=[0.1] * 768,
        created_at=now,
    )

    monkeypatch.setattr(jobs_api, "generate_job_embedding", lambda _t, _d: [0.1] * 768)
    monkeypatch.setattr(jobs_api.JobRepository, "create", staticmethod(lambda *a, **kw: fake_job))
    monkeypatch.setattr(
        jobs_api.JobRepository, "get_by_id", staticmethod(lambda _db, _id: fake_job)
    )
    monkeypatch.setattr(jobs_api.JobRepository, "update", staticmethod(lambda *a, **kw: fake_job))

    bg_create = BackgroundTasks()
    created = jobs_api.create_job(
        payload=JobCreate(
            title="Backend Engineer",
            description="Build FastAPI + SQLAlchemy microservices.",
            is_active=True,
        ),
        background_tasks=bg_create,
        current_user=hr_user,
        db=object(),  # type: ignore[arg-type]
    )
    assert created.id == str(job_id)
    assert created.has_embedding is True
    assert len(bg_create.tasks) == 1
    assert bg_create.tasks[0].func is jobs_api.evaluate_job_against_existing_resumes

    bg_patch = BackgroundTasks()
    updated = jobs_api.update_job(
        job_id=job_id,
        payload=JobUpdate(title="Senior Backend Engineer"),
        background_tasks=bg_patch,
        current_user=hr_user,
        db=object(),  # type: ignore[arg-type]
    )
    assert updated.id == str(job_id)
    assert len(bg_patch.tasks) == 1
    assert bg_patch.tasks[0].func is jobs_api.evaluate_job_against_existing_resumes


def test_job_ownership_enforcement(monkeypatch):
    hr_user = AuthenticatedUser(
        id=str(uuid.uuid4()),
        email="hr@example.com",
        full_name="HR Manager",
        role="HR",
    )
    other_job = SimpleNamespace(
        id=uuid.uuid4(),
        created_by=uuid.uuid4(),
        title="Other",
        description="Belongs to another HR user",
        is_active=True,
        embedding=None,
        created_at=datetime.now(timezone.utc),
    )
    monkeypatch.setattr(
        jobs_api.JobRepository, "get_by_id", staticmethod(lambda _db, _id: other_job)
    )

    with pytest.raises(HTTPException) as exc_info:
        jobs_api.get_job(
            job_id=other_job.id,
            current_user=hr_user,
            db=object(),  # type: ignore[arg-type]
        )
    assert exc_info.value.status_code == 403


def test_candidate_resume_results_and_retry(monkeypatch):
    candidate_id = uuid.uuid4()
    resume_id = uuid.uuid4()
    job_id = uuid.uuid4()
    score_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    candidate = AuthenticatedUser(
        id=str(candidate_id),
        email="dev@example.com",
        full_name="Alex Dev",
        role="Candidate",
    )
    fake_resume = SimpleNamespace(
        id=resume_id,
        candidate_id=candidate_id,
        file_path=f"{candidate_id}/resume.pdf",
        original_filename="resume.pdf",
        raw_text="Python FastAPI SQLAlchemy",
        parsed_data={"technical_skills": ["Python", "SQLAlchemy"]},
        processing_status="Failed",
        uploaded_at=now,
    )
    fake_score = SimpleNamespace(
        id=score_id,
        resume_id=resume_id,
        job_id=job_id,
        similarity_score=0.87,
        evaluation_score=91.0,
        strengths=["Strong SQLAlchemy experience"],
        weaknesses=[],
        verdict="Strong Match",
        explanation="Great match for backend role.",
        status="Completed",
        created_at=now,
        job=SimpleNamespace(title="Backend Engineer", description="FastAPI role", is_active=True),
    )
    updated_statuses: list[str] = []

    monkeypatch.setattr(
        resumes_api.ResumeRepository, "get_by_id", staticmethod(lambda _db, _id: fake_resume)
    )
    monkeypatch.setattr(
        resumes_api.ResumeRepository,
        "update_status",
        staticmethod(lambda _db, _id, status: updated_statuses.append(status)),
    )
    monkeypatch.setattr(
        resumes_api.ScoreRepository,
        "list_for_resume",
        staticmethod(lambda _db, _id, **kw: [fake_score]),
    )

    items = resumes_api.get_resume_results(
        resume_id=resume_id,
        limit=50,
        offset=0,
        current_user=candidate,
        db=object(),  # type: ignore[arg-type]
    )
    assert len(items) == 1
    assert items[0].evaluation_score == 91.0
    assert items[0].verdict == "Strong Match"

    bg_retry = BackgroundTasks()
    retry_resp = resumes_api.retry_resume_processing(
        resume_id=resume_id,
        background_tasks=bg_retry,
        current_user=candidate,
        db=object(),  # type: ignore[arg-type]
    )
    assert retry_resp.processing_status == "Pending"
    assert updated_statuses == ["Pending"]
    assert len(bg_retry.tasks) == 1
    assert bg_retry.tasks[0].func is resumes_api.process_resume_task
