import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, RenderJob, User
from app.schemas import ApproveRenderRequest, EditPlan, RenderJobOut
from app.security import get_current_user
from app.services.billing import calculate_charge_minutes, release_job_minutes, reserve_minutes_for_render
from app.services.storage import storage_service
from app.worker import enqueue_render_job


router = APIRouter(tags=["renders"])


def _serialize_render_job(job: RenderJob, project: Project) -> dict:
    src_url = storage_service.generate_presigned_download_url(project.source_s3_key) if project.source_s3_key else None
    out_url = storage_service.generate_presigned_download_url(job.output_s3_key) if job.output_s3_key else None
    dl_url = (
        storage_service.generate_presigned_download_url(
            job.output_s3_key,
            download_filename=f"{project.title.replace(' ', '_')}_v{job.plan_version}.mp4",
        )
        if job.output_s3_key
        else None
    )
    return RenderJobOut(
        id=job.id,
        project_id=job.project_id,
        plan_version=job.plan_version,
        status=job.status,
        progress_pct=job.progress_pct,
        current_step=job.current_step,
        minutes_charged=job.minutes_charged,
        charge_status=job.charge_status,
        watermarked=job.watermarked,
        output_size_bytes=job.output_size_bytes,
        output_duration_seconds=job.output_duration_seconds,
        estimated_cost_inr=job.estimated_cost_inr,
        worker_logs=job.worker_logs,
        error_message=job.error_message,
        retry_count=job.retry_count,
        approved_plan_json=job.approved_plan_json,
        source_preview_url=src_url,
        output_preview_url=out_url,
        download_url=dl_url,
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
    ).model_dump()


@router.post("/api/projects/{project_id}/renders", status_code=status.HTTP_201_CREATED)
def approve_and_start_render(
    project_id: uuid.UUID,
    payload: ApproveRenderRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.scalar(
        select(Project).where(
            Project.id == project_id,
            Project.user_id == user.id,
            Project.deleted_at.is_(None),
        )
    )
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if not project.source_s3_key or not project.source_duration_seconds:
        raise HTTPException(status_code=400, detail="Source video must be uploaded and validated first")
    if not project.edit_plan_json:
        raise HTTPException(status_code=400, detail="Generate or save an editing plan before approving render")
    if not payload.confirm_revision_charge:
        raise HTTPException(status_code=400, detail="You must confirm the editing-minute charge before rendering")

    # Prevent duplicate charges on double-submit via idempotency key
    existing = db.scalar(
        select(RenderJob).where(
            RenderJob.idempotency_key == payload.idempotency_key,
            RenderJob.user_id == user.id,
        )
    )
    if existing:
        return {"render_job": _serialize_render_job(existing, project), "deduplicated": True}

    validated_plan = EditPlan.model_validate(project.edit_plan_json)
    job = RenderJob(
        id=uuid.uuid4(),
        project_id=project.id,
        user_id=user.id,
        plan_version=project.plan_version,
        approved_plan_json=validated_plan.model_dump(),
        idempotency_key=payload.idempotency_key,
        status="queued",
        progress_pct=0,
        current_step="queued",
        minutes_charged=calculate_charge_minutes(project.source_duration_seconds),
        charge_status="none",
    )

    reserve_minutes_for_render(db, user, project.source_duration_seconds, job)
    project.status = "rendering"
    db.commit()
    db.refresh(job)

    try:
        enqueue_render_job(job.id)
    except Exception as exc:
        release_job_minutes(db, job.id, "Queue service unavailable")
        job.status = "failed"
        job.current_step = "failed"
        job.error_message = "Queue service temporarily unavailable. Reserved minutes were released — please retry."
        project.status = "failed"
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Render queue unavailable; reserved minutes were released cleanly. Please retry.",
        ) from exc

    return {"render_job": _serialize_render_job(job, project), "deduplicated": False}


@router.get("/api/renders/{job_id}")
def get_render_job(
    job_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = db.get(RenderJob, job_id)
    if not job or (job.user_id != user.id and user.role != "admin"):
        raise HTTPException(status_code=404, detail="Render job not found")
    project = db.get(Project, job.project_id)
    if not project or project.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Associated project was deleted")
    return {"render_job": _serialize_render_job(job, project)}


@router.post("/api/renders/{job_id}/retry")
def retry_failed_render(
    job_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = db.scalar(select(RenderJob).where(RenderJob.id == job_id).with_for_update())
    if not job or job.user_id != user.id:
        raise HTTPException(status_code=404, detail="Render job not found")
    if job.status != "failed":
        raise HTTPException(status_code=400, detail="Only failed render jobs can be retried")

    project = db.get(Project, job.project_id)
    if not project or not project.source_s3_key or project.deleted_at is not None:
        raise HTTPException(status_code=400, detail="Source video is no longer available")

    # Never charge twice:
    # - If previous failure released the reservation, re-reserve once.
    # - If reservation is still held (e.g., crash before release), reuse it without extra charge.
    if job.charge_status == "released":
        reserve_minutes_for_render(db, user, project.source_duration_seconds or 60.0, job)
    elif job.charge_status == "charged":
        # Safety guard: should never happen for failed job, never re-charge
        pass

    job.status = "queued"
    job.progress_pct = 0
    job.current_step = "queued (retry)"
    job.error_message = None
    job.completed_at = None
    job.retry_count += 1
    project.status = "rendering"
    db.commit()
    db.refresh(job)

    try:
        enqueue_render_job(job.id)
    except Exception as exc:
        release_job_minutes(db, job.id, "Queue service unavailable on retry")
        job.status = "failed"
        job.current_step = "failed"
        job.error_message = "Queue service temporarily unavailable. Reserved minutes were released — please retry."
        project.status = "failed"
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Render queue unavailable; reserved minutes were released cleanly. Please retry.",
        ) from exc

    return {"render_job": _serialize_render_job(job, project)}
