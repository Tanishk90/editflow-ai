from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import tempfile
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import AnalysisJob, Project, RenderJob, SubscriptionPlan, User
from app.schemas import (
    AnalysisJobOut,
    GeneratePlanRequest,
    ProjectOut,
    RenderJobOut,
    UpdatePlanRequest,
    UploadInitRequest,
    UploadInitResponse,
    VideoIntelligenceReport,
)
from app.security import get_current_user
from app.services.ai_planner import generate_edit_plan, list_editing_presets
from app.services.billing import calculate_charge_minutes, ensure_user_subscription
from app.services.media import (
    ALLOWED_VIDEO_EXTENSIONS,
    ALLOWED_VIDEO_MIMES,
    probe_video_file,
    validate_audio_asset,
    validate_image_asset,
)
from app.services.retention import delete_project_and_media
from app.services.storage import storage_service
from app.worker import enqueue_analysis_job


router = APIRouter(prefix="/api/projects", tags=["projects"])


def _serialize_project(project: Project, include_urls: bool = True) -> dict:
    preview_url = None
    if include_urls and project.source_s3_key and project.deleted_at is None:
        preview_url = storage_service.generate_presigned_download_url(project.source_s3_key)
    charge_mins = (
        calculate_charge_minutes(project.source_duration_seconds)
        if project.source_duration_seconds
        else Decimal("0.00")
    )
    return ProjectOut(
        id=project.id,
        title=project.title,
        prompt=project.prompt,
        preset_id=project.preset_id,
        status=project.status,
        analysis_status=project.analysis_status,
        analysis_json=project.analysis_json,
        source_filename=project.source_filename,
        source_mime_type=project.source_mime_type,
        source_size_bytes=project.source_size_bytes,
        source_duration_seconds=project.source_duration_seconds,
        source_width=project.source_width,
        source_height=project.source_height,
        source_fps=project.source_fps,
        has_logo=bool(project.logo_s3_key),
        has_music=bool(project.music_s3_key),
        edit_plan_json=project.edit_plan_json,
        plan_version=project.plan_version,
        estimated_charge_minutes=charge_mins,
        source_preview_url=preview_url,
        expires_at=project.expires_at,
        created_at=project.created_at,
        updated_at=project.updated_at,
    ).model_dump()


def _serialize_analysis_job(job: AnalysisJob) -> dict:
    return AnalysisJobOut(
        id=job.id,
        project_id=job.project_id,
        status=job.status,
        progress_pct=job.progress_pct,
        current_step=job.current_step,
        result_json=job.result_json,
        error_message=job.error_message,
        retry_count=job.retry_count,
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
    ).model_dump()


def _get_owned_project(db: Session, project_id: uuid.UUID, user: User) -> Project:
    project = db.scalar(
        select(Project).where(
            Project.id == project_id,
            Project.user_id == user.id,
            Project.deleted_at.is_(None),
        )
    )
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.get("/presets")
def get_editing_presets():
    return {"presets": [p.model_dump() for p in list_editing_presets()]}


@router.get("")
def list_projects(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    projects = db.scalars(
        select(Project)
        .where(Project.user_id == user.id, Project.deleted_at.is_(None))
        .order_by(Project.created_at.desc())
    ).all()
    return {"projects": [_serialize_project(p, include_urls=False) for p in projects]}


@router.post("/upload-init", response_model=UploadInitResponse, status_code=status.HTTP_201_CREATED)
def upload_init(
    payload: UploadInitRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ext = Path(payload.filename).suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file extension. Please upload an MP4, MOV, or WebM video.",
        )
    if payload.mime_type.lower() not in ALLOWED_VIDEO_MIMES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported MIME type '{payload.mime_type}'. Allowed: MP4, MOV, WebM.",
        )
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if payload.size_bytes > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
        )

    ensure_user_subscription(db, user)
    project_id = uuid.uuid4()
    s3_key = f"uploads/{user.id}/{project_id}/source{ext}"
    now = datetime.now(timezone.utc)

    project = Project(
        id=project_id,
        user_id=user.id,
        title=payload.title.strip(),
        prompt=payload.prompt.strip(),
        preset_id=payload.preset_id,
        status="uploading",
        analysis_status="pending",
        source_s3_key=s3_key,
        source_filename=payload.filename,
        source_mime_type=payload.mime_type,
        source_size_bytes=payload.size_bytes,
        expires_at=now + timedelta(days=user.retention_days),
    )
    db.add(project)
    db.commit()

    upload_url = storage_service.generate_presigned_upload_url(s3_key, payload.mime_type)
    return UploadInitResponse(project_id=project_id, upload_url=upload_url, s3_key=s3_key, method="PUT")


@router.post("/{project_id}/upload-complete")
def upload_complete(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _get_owned_project(db, project_id, user)
    if not project.source_s3_key or not storage_service.object_exists(project.source_s3_key):
        raise HTTPException(status_code=400, detail="Uploaded video file not found in private storage")

    sub = ensure_user_subscription(db, user)
    plan = db.get(SubscriptionPlan, sub.plan_id)
    max_duration = min(settings.MAX_VIDEO_DURATION_SECONDS, plan.max_video_seconds)
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    try:
        with tempfile.TemporaryDirectory(prefix="editflow_probe_") as tmp:
            ext = Path(project.source_s3_key).suffix or ".mp4"
            local_file = Path(tmp) / f"source{ext}"
            storage_service.download_to_path(project.source_s3_key, local_file)
            meta = probe_video_file(local_file, max_duration_seconds=max_duration, max_size_bytes=max_bytes)
    except ValueError as exc:
        storage_service.delete_object(project.source_s3_key)
        project.status = "failed"
        project.source_s3_key = None
        db.commit()
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    project.source_duration_seconds = meta.duration_seconds
    project.source_width = meta.width
    project.source_height = meta.height
    project.source_fps = meta.fps
    project.source_size_bytes = meta.size_bytes
    project.status = "uploaded"

    # Enqueue Video Intelligence analysis job in the background (cost-optimized & non-blocking)
    analysis_job = AnalysisJob(
        id=uuid.uuid4(),
        project_id=project.id,
        user_id=user.id,
        status="queued",
        progress_pct=0,
        current_step="queued",
    )
    project.analysis_status = "queued"
    db.add(analysis_job)

    if project.prompt.strip() or project.preset_id:
        edit_plan, _ = generate_edit_plan(
            prompt=project.prompt,
            duration_sec=meta.duration_seconds,
            width=meta.width,
            height=meta.height,
            has_logo=bool(project.logo_s3_key),
            has_music=bool(project.music_s3_key),
            preset_id=project.preset_id,
        )
        project.edit_plan_json = edit_plan.model_dump()
        project.plan_version += 1
        project.status = "planned"

    db.commit()
    db.refresh(project)
    db.refresh(analysis_job)
    try:
        enqueue_analysis_job(analysis_job.id)
    except Exception:
        # Do not fail upload-complete if Redis is temporarily unreachable; user can retry analysis
        pass

    return {
        "project": _serialize_project(project),
        "analysis_job": _serialize_analysis_job(analysis_job),
    }


@router.post("/{project_id}/analyze")
def trigger_analysis(
    project_id: uuid.UUID,
    force: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _get_owned_project(db, project_id, user)
    if not project.source_s3_key or not project.source_duration_seconds:
        raise HTTPException(status_code=400, detail="Upload must be completed before running AI analysis")

    # Reuse cached analysis unless force=true to optimize Whisper & compute cost
    if project.analysis_json and project.analysis_status == "completed" and not force:
        latest = db.scalar(
            select(AnalysisJob)
            .where(AnalysisJob.project_id == project.id)
            .order_by(AnalysisJob.created_at.desc())
        )
        return {
            "project": _serialize_project(project),
            "analysis_job": _serialize_analysis_job(latest) if latest else None,
            "cached": True,
        }

    job = AnalysisJob(
        id=uuid.uuid4(),
        project_id=project.id,
        user_id=user.id,
        status="queued",
        progress_pct=0,
        current_step="queued",
    )
    project.analysis_status = "queued"
    db.add(job)
    db.commit()
    db.refresh(job)
    try:
        enqueue_analysis_job(job.id)
    except Exception as exc:
        job.status = "failed"
        job.current_step = "failed"
        job.error_message = "Queue service unavailable. Click Re-analyze to retry."
        project.analysis_status = "failed"
        db.commit()
        raise HTTPException(
            status_code=503,
            detail="Analysis queue unavailable; please retry in a moment.",
        ) from exc

    return {
        "project": _serialize_project(project),
        "analysis_job": _serialize_analysis_job(job),
        "cached": False,
    }


@router.get("/{project_id}/analysis")
def get_analysis_status(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _get_owned_project(db, project_id, user)
    latest = db.scalar(
        select(AnalysisJob)
        .where(AnalysisJob.project_id == project.id)
        .order_by(AnalysisJob.created_at.desc())
    )
    return {
        "analysis_status": project.analysis_status,
        "analysis_json": project.analysis_json,
        "analysis_job": _serialize_analysis_job(latest) if latest else None,
    }


@router.post("/{project_id}/analysis/retry")
def retry_analysis(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _get_owned_project(db, project_id, user)
    latest = db.scalar(
        select(AnalysisJob)
        .where(AnalysisJob.project_id == project.id)
        .order_by(AnalysisJob.created_at.desc())
    )
    if not latest:
        return trigger_analysis(project_id=project_id, force=True, user=user, db=db)

    latest.status = "queued"
    latest.progress_pct = 0
    latest.current_step = "queued (retry)"
    latest.error_message = None
    latest.completed_at = None
    latest.retry_count += 1
    project.analysis_status = "queued"
    db.commit()
    db.refresh(latest)
    try:
        enqueue_analysis_job(latest.id)
    except Exception as exc:
        latest.status = "failed"
        latest.current_step = "failed"
        latest.error_message = "Queue service unavailable. Click Re-analyze to retry."
        project.analysis_status = "failed"
        db.commit()
        raise HTTPException(
            status_code=503,
            detail="Analysis queue unavailable; please retry in a moment.",
        ) from exc
    return {"analysis_job": _serialize_analysis_job(latest)}


async def _save_upload_stream(file: UploadFile, dest_path: Path, max_bytes: int, label: str) -> None:
    total = 0
    with dest_path.open("wb") as out:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"{label} exceeds {round(max_bytes / (1024 * 1024))} MB limit",
                )
            out.write(chunk)


@router.post("/{project_id}/assets/logo")
async def upload_logo_asset(
    project_id: uuid.UUID,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _get_owned_project(db, project_id, user)
    ext = Path(file.filename or "logo.png").suffix.lower() or ".png"
    if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
        raise HTTPException(status_code=400, detail="Logo must be PNG, JPEG, or WebP")

    with tempfile.TemporaryDirectory(prefix="editflow_logo_") as tmp:
        tmp_path = Path(tmp) / f"logo{ext}"
        await _save_upload_stream(file, tmp_path, 10 * 1024 * 1024, "Logo image")
        try:
            validate_image_asset(tmp_path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        key = f"assets/{user.id}/{project.id}/logo{ext}"
        storage_service.upload_from_path(tmp_path, key, content_type=file.content_type or "image/png")

    project.logo_s3_key = key
    db.commit()
    return {"ok": True, "has_logo": True}


@router.post("/{project_id}/assets/music")
async def upload_music_asset(
    project_id: uuid.UUID,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _get_owned_project(db, project_id, user)
    ext = Path(file.filename or "music.mp3").suffix.lower() or ".mp3"
    if ext not in {".mp3", ".wav", ".aac", ".m4a", ".ogg"}:
        raise HTTPException(status_code=400, detail="Background music must be MP3, WAV, AAC, M4A, or OGG")

    with tempfile.TemporaryDirectory(prefix="editflow_music_") as tmp:
        tmp_path = Path(tmp) / f"music{ext}"
        await _save_upload_stream(file, tmp_path, 50 * 1024 * 1024, "Background music file")
        try:
            duration = validate_audio_asset(tmp_path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        key = f"assets/{user.id}/{project.id}/music{ext}"
        storage_service.upload_from_path(tmp_path, key, content_type=file.content_type or "audio/mpeg")

    project.music_s3_key = key
    db.commit()
    return {"ok": True, "has_music": True, "music_duration_seconds": round(duration, 2)}


@router.get("/{project_id}")
def get_project(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _get_owned_project(db, project_id, user)
    jobs = db.scalars(
        select(RenderJob)
        .where(RenderJob.project_id == project.id)
        .order_by(RenderJob.created_at.desc())
    ).all()
    latest_analysis = db.scalar(
        select(AnalysisJob)
        .where(AnalysisJob.project_id == project.id)
        .order_by(AnalysisJob.created_at.desc())
    )
    serialized_jobs = []
    for j in jobs:
        out_preview = storage_service.generate_presigned_download_url(j.output_s3_key) if j.output_s3_key else None
        dl_url = (
            storage_service.generate_presigned_download_url(
                j.output_s3_key,
                download_filename=f"{project.title.replace(' ', '_')}_v{j.plan_version}.mp4",
            )
            if j.output_s3_key
            else None
        )
        serialized_jobs.append(
            RenderJobOut(
                id=j.id,
                project_id=j.project_id,
                plan_version=j.plan_version,
                status=j.status,
                progress_pct=j.progress_pct,
                current_step=j.current_step,
                minutes_charged=j.minutes_charged,
                charge_status=j.charge_status,
                watermarked=j.watermarked,
                output_size_bytes=j.output_size_bytes,
                output_duration_seconds=j.output_duration_seconds,
                estimated_cost_inr=j.estimated_cost_inr,
                worker_logs=j.worker_logs,
                error_message=j.error_message,
                retry_count=j.retry_count,
                approved_plan_json=j.approved_plan_json,
                source_preview_url=storage_service.generate_presigned_download_url(project.source_s3_key)
                if project.source_s3_key
                else None,
                output_preview_url=out_preview,
                download_url=dl_url,
                created_at=j.created_at,
                started_at=j.started_at,
                completed_at=j.completed_at,
            ).model_dump()
        )
    return {
        "project": _serialize_project(project),
        "analysis_job": _serialize_analysis_job(latest_analysis) if latest_analysis else None,
        "render_jobs": serialized_jobs,
    }


@router.post("/{project_id}/plan")
def generate_project_plan(
    project_id: uuid.UUID,
    payload: GeneratePlanRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _get_owned_project(db, project_id, user)
    if not project.source_duration_seconds:
        raise HTTPException(status_code=400, detail="Upload must be completed and validated before planning edits")

    analysis_report: VideoIntelligenceReport | None = None
    if project.analysis_json:
        try:
            analysis_report = VideoIntelligenceReport.model_validate(project.analysis_json)
        except Exception:
            analysis_report = None

    chosen_preset = payload.preset_id if payload.preset_id is not None else project.preset_id
    plan, provider_used = generate_edit_plan(
        prompt=payload.prompt,
        duration_sec=project.source_duration_seconds,
        width=project.source_width or 1280,
        height=project.source_height or 720,
        has_logo=bool(project.logo_s3_key),
        has_music=bool(project.music_s3_key),
        analysis=analysis_report,
        preset_id=chosen_preset,
    )
    project.prompt = payload.prompt.strip()
    project.preset_id = chosen_preset
    project.edit_plan_json = plan.model_dump()
    project.plan_version += 1
    if project.status == "uploaded":
        project.status = "planned"
    db.commit()
    db.refresh(project)
    return {
        "project": _serialize_project(project),
        "ai_provider": provider_used,
    }


@router.put("/{project_id}/plan")
def update_project_plan(
    project_id: uuid.UUID,
    payload: UpdatePlanRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _get_owned_project(db, project_id, user)
    project.edit_plan_json = payload.edit_plan.model_dump()
    project.plan_version += 1
    if project.status == "uploaded":
        project.status = "planned"
    db.commit()
    db.refresh(project)
    return {"project": _serialize_project(project)}


@router.delete("/{project_id}")
def delete_project(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _get_owned_project(db, project_id, user)
    delete_project_and_media(db, project)
    db.commit()
    return {"ok": True, "deleted_project_id": str(project_id)}
