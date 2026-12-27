from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import datetime, timezone
import gc
import logging
from pathlib import Path
import tempfile
import threading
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

_REDIS_POOL: redis.ConnectionPool | None = None
_REDIS_URL_LOCK = threading.Lock()
_REDIS_POOL_URL: str | None = None
_WAKEUP_EVENT = threading.Event()


def resolve_queue_backend() -> str:
    mode = settings.QUEUE_BACKEND.strip().lower()
    if mode == "postgres":
        return "postgres"
    if mode == "redis":
        return "redis"
    return "redis" if settings.REDIS_URL.strip() else "postgres"


def get_redis_client() -> redis.Redis:
    global _REDIS_POOL, _REDIS_POOL_URL
    url = settings.REDIS_URL.strip()
    if not url:
        raise RuntimeError("REDIS_URL is not configured")
    with _REDIS_URL_LOCK:
        if _REDIS_POOL is None or _REDIS_POOL_URL != url:
            _REDIS_POOL = redis.ConnectionPool.from_url(
                url,
                decode_responses=True,
                max_connections=5,
                socket_connect_timeout=5,
                socket_timeout=10,
                retry_on_timeout=True,
            )
            _REDIS_POOL_URL = url
    return redis.Redis(connection_pool=_REDIS_POOL)


def enqueue_render_job(job_id: UUID) -> None:
    backend = resolve_queue_backend()
    if backend == "postgres":
        _WAKEUP_EVENT.set()
        return

    try:
        client = get_redis_client()
        client.lpush(RENDER_QUEUE_KEY, str(job_id))
        _WAKEUP_EVENT.set()
    except Exception as exc:
        if settings.QUEUE_BACKEND.strip().lower() == "redis":
            raise
        logger.warning("Redis unavailable for render enqueue (%s); falling back to PostgreSQL queue", exc)
        _WAKEUP_EVENT.set()


def enqueue_analysis_job(job_id: UUID) -> None:
    backend = resolve_queue_backend()
    if backend == "postgres":
        _WAKEUP_EVENT.set()
        return

    try:
        client = get_redis_client()
        client.lpush(ANALYSIS_QUEUE_KEY, str(job_id))
        _WAKEUP_EVENT.set()
    except Exception as exc:
        if settings.QUEUE_BACKEND.strip().lower() == "redis":
            raise
        logger.warning("Redis unavailable for analysis enqueue (%s); falling back to PostgreSQL queue", exc)
        _WAKEUP_EVENT.set()


def recover_orphaned_jobs() -> dict[str, int]:
    """
    Recover jobs after server restarts, Render sleep, or non-persistent Redis restarts:
    - Any job left in 'processing' when the process stopped is failed cleanly and releases reserved minutes.
    - Any job left in 'queued' in PostgreSQL is re-pushed to Redis when Redis queue mode is active.
    """
    interrupted_renders = 0
    interrupted_analyses = 0
    requeued_renders = 0
    requeued_analyses = 0

    with SessionLocal() as db:
        stuck_renders = db.scalars(select(RenderJob).where(RenderJob.status == "processing")).all()
        for job in stuck_renders:
            release_job_minutes(db, job.id, "Interrupted by server restart")
            job.status = "failed"
            job.current_step = "failed"
            job.error_message = (
                "Render was interrupted by a server restart or sleep. Reserved minutes were released — click Retry to run again."
            )
            job.completed_at = datetime.now(timezone.utc)
            project = db.get(Project, job.project_id)
            if project and project.deleted_at is None:
                project.status = "failed"
            interrupted_renders += 1

        stuck_analyses = db.scalars(select(AnalysisJob).where(AnalysisJob.status == "processing")).all()
        for ajob in stuck_analyses:
            ajob.status = "failed"
            ajob.current_step = "failed"
            ajob.error_message = "AI analysis was interrupted by a server restart. Click Re-analyze to retry."
            ajob.completed_at = datetime.now(timezone.utc)
            project = db.get(Project, ajob.project_id)
            if project and project.deleted_at is None:
                project.analysis_status = "failed"
            interrupted_analyses += 1

        queued_renders = db.scalars(select(RenderJob).where(RenderJob.status == "queued")).all()
        queued_analyses = db.scalars(select(AnalysisJob).where(AnalysisJob.status == "queued")).all()
        db.commit()

    if resolve_queue_backend() == "redis":
        try:
            client = get_redis_client()
            existing_renders = set(client.lrange(RENDER_QUEUE_KEY, 0, -1))
            for rj in queued_renders:
                if str(rj.id) not in existing_renders:
                    client.lpush(RENDER_QUEUE_KEY, str(rj.id))
                    requeued_renders += 1

            existing_analyses = set(client.lrange(ANALYSIS_QUEUE_KEY, 0, -1))
            for aj in queued_analyses:
                if str(aj.id) not in existing_analyses:
                    client.lpush(ANALYSIS_QUEUE_KEY, str(aj.id))
                    requeued_analyses += 1
        except Exception as exc:
            logger.warning("Could not re-queue pending jobs to Redis during recovery: %s", exc)
    else:
        requeued_renders = len(queued_renders)
        requeued_analyses = len(queued_analyses)
        if requeued_renders or requeued_analyses:
            _WAKEUP_EVENT.set()

    summary = {
        "interrupted_renders": interrupted_renders,
        "interrupted_analyses": interrupted_analyses,
        "requeued_renders": requeued_renders,
        "requeued_analyses": requeued_analyses,
    }
    if any(summary.values()):
        logger.info("Worker recovery completed: %s", summary)
    return summary


def _claim_next_postgres_job() -> tuple[str, str] | None:
    """Atomically claim the oldest queued job from PostgreSQL using SKIP LOCKED."""
    with SessionLocal() as db:
        analysis_job = db.scalar(
            select(AnalysisJob)
            .where(AnalysisJob.status == "queued")
            .order_by(AnalysisJob.created_at.asc())
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if analysis_job:
            analysis_job.status = "processing"
            analysis_job.started_at = datetime.now(timezone.utc)
            analysis_job.progress_pct = 2
            analysis_job.current_step = "Starting worker"
            analysis_job.error_message = None
            project = db.get(Project, analysis_job.project_id)
            if project and project.deleted_at is None:
                project.analysis_status = "processing"
            job_id = str(analysis_job.id)
            db.commit()
            return ("analysis", job_id)

        render_job = db.scalar(
            select(RenderJob)
            .where(RenderJob.status == "queued")
            .order_by(RenderJob.created_at.asc())
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if render_job:
            render_job.status = "processing"
            render_job.started_at = datetime.now(timezone.utc)
            render_job.progress_pct = 2
            render_job.current_step = "Starting worker"
            render_job.error_message = None
            project = db.get(Project, render_job.project_id)
            if project and project.deleted_at is None:
                project.status = "rendering"
            job_id = str(render_job.id)
            db.commit()
            return ("render", job_id)

    return None


def process_analysis_job(job_id_str: str, already_claimed: bool = False) -> None:
    job_id = UUID(job_id_str)
    logger.info("Starting video intelligence analysis job %s", job_id)

    with SessionLocal() as db:
        job = db.scalar(select(AnalysisJob).where(AnalysisJob.id == job_id).with_for_update())
        if not job:
            logger.warning("Analysis job %s not found", job_id)
            return
        if job.status == "completed" or (job.status == "processing" and not already_claimed):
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
        if not job.started_at:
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
    finally:
        gc.collect()


def process_render_job(job_id_str: str, already_claimed: bool = False) -> None:
    job_id = UUID(job_id_str)
    logger.info("Starting render job %s", job_id)

    with SessionLocal() as db:
        job = db.scalar(select(RenderJob).where(RenderJob.id == job_id).with_for_update())
        if not job:
            logger.warning("Render job %s not found", job_id)
            return
        if job.status == "completed" or (job.status == "processing" and not already_claimed):
            logger.info("Render job %s already %s; skipping", job_id, job.status)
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
        if not job.started_at:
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
    finally:
        gc.collect()


def run_worker_loop(stop_event: threading.Event | None = None) -> None:
    max_workers = max(1, settings.WORKER_CONCURRENCY)
    backend = resolve_queue_backend()
    logger.info(
        "EditFlow worker started (queue_backend=%s, concurrency=%s, low_memory=%s)",
        backend,
        max_workers,
        settings.LOW_MEMORY_MODE,
    )
    try:
        recover_orphaned_jobs()
    except Exception as exc:
        logger.warning("Initial job recovery warning: %s", exc)

    last_retention_sweep = 0.0
    active_futures: set[Future] = set()

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        while not (stop_event and stop_event.is_set()):
            # Prune completed futures and wait if all worker slots are occupied
            active_futures = {f for f in active_futures if not f.done()}
            if len(active_futures) >= max_workers:
                wait(active_futures, timeout=1.0, return_when=FIRST_COMPLETED)
                continue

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

            backend = resolve_queue_backend()
            if backend == "redis":
                try:
                    client = get_redis_client()
                    item = client.brpop([ANALYSIS_QUEUE_KEY, RENDER_QUEUE_KEY], timeout=2)
                    if item:
                        queue_name, job_id_str = item
                        if queue_name == ANALYSIS_QUEUE_KEY:
                            active_futures.add(pool.submit(process_analysis_job, job_id_str))
                        else:
                            active_futures.add(pool.submit(process_render_job, job_id_str))
                        continue
                except Exception as exc:
                    if settings.QUEUE_BACKEND.strip().lower() == "redis":
                        logger.error("Redis worker loop error: %s", exc)
                        time.sleep(2)
                        continue
                    logger.warning("Redis unavailable in worker (%s); checking PostgreSQL queue", exc)

            # PostgreSQL durable queue (primary in postgres mode, fallback in auto mode)
            try:
                claimed = _claim_next_postgres_job()
                if claimed:
                    kind, job_id_str = claimed
                    if kind == "analysis":
                        active_futures.add(pool.submit(process_analysis_job, job_id_str, True))
                    else:
                        active_futures.add(pool.submit(process_render_job, job_id_str, True))
                    continue
            except Exception as exc:
                logger.error("PostgreSQL worker poll error: %s", exc)
                time.sleep(2)
                continue

            _WAKEUP_EVENT.wait(timeout=max(0.5, settings.POSTGRES_POLL_INTERVAL_SECONDS))
            _WAKEUP_EVENT.clear()


if __name__ == "__main__":
    run_worker_loop()
