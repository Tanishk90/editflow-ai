from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import logging
from pathlib import Path
import tempfile
import time
from uuid import UUID

import redis
from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import AnalysisJob, Project, RenderJob
from app.schemas import EditPlan, VideoIntelligenceReport
from app.services.ai_planner import generate_edit_plan
from app.services.billing import finalize_job_minutes, release_job_minutes
from app.services.ffmpeg_renderer import render_video_with_plan
from app.services.intelligence.pipeline import run_video_intelligence
from app.services.retention import purge_expired_projects
from app.services.storage import storage_service


logger = logging.getLogger("editflow.worker")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

RENDER_QUEUE_KEY = "editflow:render_queue"
ANALYSIS_QUEUE_KEY = "editflow:analysis_queue"


def get_redis_client() -> redis.Redis:
    return redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)


def enqueue_render_job(job_id: UUID) -> None:
    client = get_redis_client()
    client.lpush(RENDER_QUEUE_KEY, str(job_id))


def enqueue_analysis_job(job_id: UUID) -> None:
    client = get_redis_client()
    client.lpush(ANALYSIS_QUEUE_KEY, str(job_id))


def process_analysis_job(job_id_str: str) -> None:
    job_id = UUID(job_id_str)
    logger.info("Starting video intelligence analysis job %s", job_id)

    with SessionLocal() as db:
        job = db.scalar(select(AnalysisJob).where(AnalysisJob.id == job_id).with_for_update())
        if not job:
            logger.warning("Analysis job %s not found", job_id)
            return
        if job.status == "completed":
            return

        project = db.get(Project, job.project_id)
        if not project or not project.source_s3_key or project.deleted_at is not None:
            job.status = "failed"
            job.error_message = "Project or source video is no longer available"
            job.completed_at = datetime.now(timezone.utc)
            if project:
                project.analysis_status = "failed"
            db.commit()
            return

        job.status = "processing"
        job.started_at = datetime.now(timezone.utc)
        job.progress_pct = 5
        job.current_step = "Downloading video for AI analysis"
        job.error_message = None
        project.analysis_status = "processing"
        db.commit()

        source_key = project.source_s3_key
        project_id = project.id

    def update_progress(pct: int, step: str) -> None:
        with SessionLocal() as pdb:
            pjob = pdb.get(AnalysisJob, job_id)
            if pjob and pjob.status == "processing":
                pjob.progress_pct = pct
                pjob.current_step = step
                pdb.commit()

    try:
        with tempfile.TemporaryDirectory(prefix=f"editflow_intel_{job_id}_") as tmp:
            tmp_dir = Path(tmp)
            src_ext = Path(source_key).suffix or ".mp4"
            source_path = tmp_dir / f"source{src_ext}"
            storage_service.download_to_path(source_key, source_path)

            report: VideoIntelligenceReport = run_video_intelligence(
                video_path=source_path,
                work_dir=tmp_dir / "intel",
                language="en",
                on_progress=update_progress,
            )
            report_dict = report.model_dump()

        with SessionLocal() as db:
            job = db.get(AnalysisJob, job_id)
            project = db.get(Project, project_id)
            if job:
                job.status = "completed"
                job.progress_pct = 100
                job.current_step = "completed"
                job.result_json = report_dict
                job.completed_at = datetime.now(timezone.utc)
            if project and project.deleted_at is None:
                project.analysis_status = "completed"
                project.analysis_json = report_dict
                if project.prompt.strip() or project.preset_id:
                    plan, _ = generate_edit_plan(
                        prompt=project.prompt,
                        duration_sec=project.source_duration_seconds or 1.0,
                        width=project.source_width or 1280,
                        height=project.source_height or 720,
                        has_logo=bool(project.logo_s3_key),
                        has_music=bool(project.music_s3_key),
                        analysis=report,
                        preset_id=project.preset_id,
                    )
                    project.edit_plan_json = plan.model_dump()
                    project.plan_version += 1
                    if project.status == "uploaded":
                        project.status = "planned"
            db.commit()
            logger.info("Completed analysis job %s", job_id)

    except Exception as exc:
        logger.exception("Analysis job %s failed: %s", job_id, exc)
        with SessionLocal() as db:
            job = db.get(AnalysisJob, job_id)
            if job:
                job.status = "failed"
                job.current_step = "failed"
                job.error_message = str(exc)[:1000]
                job.completed_at = datetime.now(timezone.utc)
                project = db.get(Project, job.project_id)
                if project and project.deleted_at is None:
                    project.analysis_status = "failed"
                db.commit()


def process_render_job(job_id_str: str) -> None:
    job_id = UUID(job_id_str)
    logger.info("Starting render job %s", job_id)

    with SessionLocal() as db:
        job = db.scalar(select(RenderJob).where(RenderJob.id == job_id).with_for_update())
        if not job:
            logger.warning("Render job %s not found", job_id)
            return
        if job.status == "completed":
            logger.info("Render job %s already completed; skipping", job_id)
            return
        project = db.get(Project, job.project_id)
        if not project or not project.source_s3_key or project.deleted_at is not None:
            release_job_minutes(db, job.id, "Project or source video deleted")
            job.status = "failed"
            job.error_message = "Project or source video is no longer available"
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
            return

        job.status = "processing"
        job.started_at = datetime.now(timezone.utc)
        job.progress_pct = 5
        job.current_step = "Downloading source media"
        job.error_message = None
        project.status = "rendering"
        db.commit()

        source_key = project.source_s3_key
        logo_key = project.logo_s3_key
        music_key = project.music_s3_key
        user_id = project.user_id
        project_id = project.id
        watermarked = job.watermarked
        plan = EditPlan.model_validate(job.approved_plan_json)

    def update_progress(pct: int, step: str) -> None:
        with SessionLocal() as pdb:
            pjob = pdb.get(RenderJob, job_id)
            if pjob and pjob.status == "processing":
                pjob.progress_pct = pct
                pjob.current_step = step
                pdb.commit()

    try:
        with tempfile.TemporaryDirectory(prefix=f"editflow_{job_id}_") as tmp:
            tmp_dir = Path(tmp)
            src_ext = Path(source_key).suffix or ".mp4"
            source_path = tmp_dir / f"source{src_ext}"
            storage_service.download_to_path(source_key, source_path)

            logo_path: Path | None = None
            if logo_key and plan.logo_overlay.enabled:
                logo_path = tmp_dir / f"logo{Path(logo_key).suffix or '.png'}"
                storage_service.download_to_path(logo_key, logo_path)

            music_path: Path | None = None
            if music_key and plan.background_music.enabled:
                music_path = tmp_dir / f"music{Path(music_key).suffix or '.mp3'}"
                storage_service.download_to_path(music_key, music_path)

            output_path = tmp_dir / "rendered.mp4"
            result = render_video_with_plan(
                source_path=source_path,
                output_path=output_path,
                work_dir=tmp_dir / "work",
                plan=plan,
                logo_path=logo_path,
                music_path=music_path,
                watermarked=watermarked,
                on_progress=update_progress,
            )

            output_key = f"renders/{user_id}/{project_id}/{job_id}.mp4"
            storage_service.upload_from_path(output_path, output_key, content_type="video/mp4")

        with SessionLocal() as db:
            job = db.get(RenderJob, job_id)
            project = db.get(Project, project_id)
            finalize_job_minutes(db, job_id)
            job.status = "completed"
            job.progress_pct = 100
            job.current_step = "completed"
            job.output_s3_key = output_key
            job.output_size_bytes = result["output_size_bytes"]
            job.output_duration_seconds = result["output_duration_seconds"]
            job.worker_logs = result["logs"]
            job.completed_at = datetime.now(timezone.utc)
            if project and project.deleted_at is None:
                project.status = "completed"
            db.commit()
            logger.info("Completed render job %s", job_id)

    except Exception as exc:
        logger.exception("Render job %s failed: %s", job_id, exc)
        with SessionLocal() as db:
            release_job_minutes(db, job_id, str(exc))
            job = db.get(RenderJob, job_id)
            if job:
                job.status = "failed"
                job.current_step = "failed"
                job.error_message = str(exc)[:1000]
                job.completed_at = datetime.now(timezone.utc)
                project = db.get(Project, job.project_id)
                if project and project.deleted_at is None:
                    project.status = "failed"
                db.commit()


def run_worker_loop() -> None:
    client = get_redis_client()
    logger.info("EditFlow Redis worker started (concurrency=%s)", settings.WORKER_CONCURRENCY)
    last_retention_sweep = 0.0
    with ThreadPoolExecutor(max_workers=settings.WORKER_CONCURRENCY) as pool:
        while True:
            now = time.time()
            if now - last_retention_sweep > 600:
                try:
                    with SessionLocal() as db:
                        purged = purge_expired_projects(db)
                        if purged:
                            logger.info("Auto-retention purged %d expired projects", purged)
                except Exception as exc:
                    logger.warning("Retention sweep error: %s", exc)
                last_retention_sweep = now

            try:
                item = client.brpop([ANALYSIS_QUEUE_KEY, RENDER_QUEUE_KEY], timeout=5)
                if item:
                    queue_name, job_id_str = item
                    if queue_name == ANALYSIS_QUEUE_KEY:
                        pool.submit(process_analysis_job, job_id_str)
                    else:
                        pool.submit(process_render_job, job_id_str)
            except Exception as exc:
                logger.error("Redis worker loop error: %s", exc)
                time.sleep(2)


if __name__ == "__main__":
    run_worker_loop()
