from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Project, RenderJob
from app.services.storage import storage_service


def delete_project_and_media(db: Session, project: Project) -> None:
    storage_service.delete_object(project.source_s3_key)
    storage_service.delete_object(project.logo_s3_key)
    storage_service.delete_object(project.music_s3_key)
    jobs = db.scalars(select(RenderJob).where(RenderJob.project_id == project.id)).all()
    for job in jobs:
        storage_service.delete_object(job.output_s3_key)

    project.status = "deleted"
    project.deleted_at = datetime.now(timezone.utc)
    project.source_s3_key = None
    project.logo_s3_key = None
    project.music_s3_key = None


def purge_expired_projects(db: Session) -> int:
    now = datetime.now(timezone.utc)
    expired = db.scalars(
        select(Project).where(
            Project.expires_at.is_not(None),
            Project.expires_at <= now,
            Project.deleted_at.is_(None),
        )
    ).all()
    for proj in expired:
        delete_project_and_media(db, proj)
    if expired:
        db.commit()
    return len(expired)
