from datetime import datetime, timezone
import threading
import time
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.models import AnalysisJob, Project, RenderJob
from app.services.storage import StorageService
from app.worker import ANALYSIS_QUEUE_KEY, RENDER_QUEUE_KEY, get_redis_client, recover_orphaned_jobs, run_worker_loop
from tests.generate_sample_video import generate_sample_mp4


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _signup_starter(client, prefix: str = "resil") -> str:
    email = f"{prefix}_{uuid.uuid4().hex[:8]}@editflow-demo.com"
    resp = client.post(
        "/api/auth/signup",
        json={"email": email, "password": "Password123!", "full_name": "Resilience User"},
    )
    assert resp.status_code == 201
    token = resp.json()["access_token"]
    tx_id = client.post(
        "/api/billing/checkout",
        headers=_auth_headers(token),
        json={"plan_code": "starter", "payment_mode": "test"},
    ).json()["transaction_id"]
    client.post(
        "/api/billing/verify",
        headers=_auth_headers(token),
        json={"transaction_id": tx_id, "simulate_test_payment": True},
    )
    return token


def test_embedded_worker_starts_and_processes_queued_render(monkeypatch, tmp_path):
    # Clear any leftover test queue items from earlier synchronous tests
    get_redis_client().delete(RENDER_QUEUE_KEY, ANALYSIS_QUEUE_KEY)
    monkeypatch.setattr(settings, "RUN_EMBEDDED_WORKER", True)
    monkeypatch.setattr(settings, "WORKER_CONCURRENCY", 1)

    with TestClient(app) as live_client:
        health = live_client.get("/health").json()
        assert health["embedded_worker"] is True

        token = _signup_starter(live_client, "emb")
        vid = generate_sample_mp4(tmp_path / "emb.mp4", duration_sec=4.0)
        init_res = live_client.post(
            "/api/projects/upload-init",
            headers=_auth_headers(token),
            json={
                "title": "Embedded Worker Clip",
                "filename": "emb.mp4",
                "mime_type": "video/mp4",
                "size_bytes": vid.stat().st_size,
                "prompt": "Crop to 9:16",
            },
        ).json()
        proj_id = init_res["project_id"]
        live_client.put(
            init_res["upload_url"].replace(settings.BACKEND_URL.rstrip("/"), ""),
            content=vid.read_bytes(),
            headers={"Content-Type": "video/mp4"},
        )
        live_client.post(f"/api/projects/{proj_id}/upload-complete", headers=_auth_headers(token))

        render_res = live_client.post(
            f"/api/projects/{proj_id}/renders",
            headers=_auth_headers(token),
            json={"idempotency_key": f"emb_{uuid.uuid4().hex}", "confirm_revision_charge": True},
        )
        assert render_res.status_code == 201
        job_id = render_res.json()["render_job"]["id"]

        # Wait up to 25s for embedded worker thread to pick up and finish job via Redis
        deadline = time.time() + 25.0
        final_status = None
        while time.time() < deadline:
            data = live_client.get(f"/api/renders/{job_id}", headers=_auth_headers(token)).json()["render_job"]
            final_status = data["status"]
            if final_status in {"completed", "failed"}:
                break
            time.sleep(0.3)

        assert final_status == "completed", f"Embedded worker did not complete job: {final_status}"


def test_orphan_recovery_after_server_and_redis_restart(client, tmp_path):
    token = _signup_starter(client, "orphan")
    vid = generate_sample_mp4(tmp_path / "orphan.mp4", duration_sec=4.0)
    init_res = client.post(
        "/api/projects/upload-init",
        headers=_auth_headers(token),
        json={
            "title": "Orphan Recovery",
            "filename": "orphan.mp4",
            "mime_type": "video/mp4",
            "size_bytes": vid.stat().st_size,
            "prompt": "Crop to 16:9",
        },
    ).json()
    proj_id = init_res["project_id"]
    client.put(
        init_res["upload_url"].replace(settings.BACKEND_URL.rstrip("/"), ""),
        content=vid.read_bytes(),
        headers={"Content-Type": "video/mp4"},
    )
    client.post(f"/api/projects/{proj_id}/upload-complete", headers=_auth_headers(token))

    # Create a render job, simulate it got stuck in 'processing' during crash, plus another queued job whose Redis entry was wiped
    r1 = client.post(
        f"/api/projects/{proj_id}/renders",
        headers=_auth_headers(token),
        json={"idempotency_key": f"orp1_{uuid.uuid4().hex}", "confirm_revision_charge": True},
    ).json()["render_job"]

    with SessionLocal() as db:
        j1 = db.get(RenderJob, uuid.UUID(r1["id"]))
        j1.status = "processing"
        j1.started_at = datetime.now(timezone.utc)
        db.commit()

    # Wipe Redis queues to simulate non-persistent free Key Value restart
    r_client = get_redis_client()
    r_client.delete(RENDER_QUEUE_KEY, ANALYSIS_QUEUE_KEY)

    summary = recover_orphaned_jobs()
    assert summary["interrupted_renders"] >= 1

    # Verify interrupted job failed cleanly & released reserved minutes
    j1_after = client.get(f"/api/renders/{r1['id']}", headers=_auth_headers(token)).json()["render_job"]
    assert j1_after["status"] == "failed"
    assert j1_after["charge_status"] == "released"
    me = client.get("/api/auth/me", headers=_auth_headers(token)).json()["subscription"]
    assert float(me["minutes_reserved"]) == 0.0


def test_redis_enqueue_failure_releases_reserved_minutes(monkeypatch, client, tmp_path):
    token = _signup_starter(client, "redisfail")
    vid = generate_sample_mp4(tmp_path / "rfail.mp4", duration_sec=4.0)
    init_res = client.post(
        "/api/projects/upload-init",
        headers=_auth_headers(token),
        json={
            "title": "Redis Failure Guard",
            "filename": "rfail.mp4",
            "mime_type": "video/mp4",
            "size_bytes": vid.stat().st_size,
            "prompt": "Crop to 1:1",
        },
    ).json()
    proj_id = init_res["project_id"]
    client.put(
        init_res["upload_url"].replace(settings.BACKEND_URL.rstrip("/"), ""),
        content=vid.read_bytes(),
        headers={"Content-Type": "video/mp4"},
    )
    client.post(f"/api/projects/{proj_id}/upload-complete", headers=_auth_headers(token))

    def broken_enqueue(_job_id):
        raise ConnectionError("Simulated Redis outage")

    monkeypatch.setattr("app.routers.renders.enqueue_render_job", broken_enqueue)
    res = client.post(
        "/api/projects/{proj_id}/renders".format(proj_id=proj_id),
        headers=_auth_headers(token),
        json={"idempotency_key": f"rfail_{uuid.uuid4().hex}", "confirm_revision_charge": True},
    )
    assert res.status_code == 503
    me = client.get("/api/auth/me", headers=_auth_headers(token)).json()["subscription"]
    assert float(me["minutes_reserved"]) == 0.0


def test_postgres_queue_mode_without_redis(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "QUEUE_BACKEND", "postgres")
    monkeypatch.setattr(settings, "REDIS_URL", "")
    monkeypatch.setattr(settings, "RUN_EMBEDDED_WORKER", True)
    monkeypatch.setattr(settings, "WORKER_CONCURRENCY", 1)

    with TestClient(app) as live_client:
        health = live_client.get("/health").json()
        assert health["queue_backend"] == "postgres"
        assert health["embedded_worker"] is True

        token = _signup_starter(live_client, "pgq")
        vid = generate_sample_mp4(tmp_path / "pgq.mp4", duration_sec=3.0)
        init_res = live_client.post(
            "/api/projects/upload-init",
            headers=_auth_headers(token),
            json={
                "title": "Postgres Queue Render",
                "filename": "pgq.mp4",
                "mime_type": "video/mp4",
                "size_bytes": vid.stat().st_size,
                "prompt": "Crop to 1:1 square",
            },
        ).json()
        proj_id = init_res["project_id"]
        live_client.put(
            init_res["upload_url"].replace(settings.BACKEND_URL.rstrip("/"), ""),
            content=vid.read_bytes(),
            headers={"Content-Type": "video/mp4"},
        )
        live_client.post(f"/api/projects/{proj_id}/upload-complete", headers=_auth_headers(token))

        render_res = live_client.post(
            f"/api/projects/{proj_id}/renders",
            headers=_auth_headers(token),
            json={"idempotency_key": f"pgq_{uuid.uuid4().hex}", "confirm_revision_charge": True},
        )
        assert render_res.status_code == 201
        job_id = render_res.json()["render_job"]["id"]

        deadline = time.time() + 25.0
        final_status = None
        while time.time() < deadline:
            data = live_client.get(f"/api/renders/{job_id}", headers=_auth_headers(token)).json()["render_job"]
            final_status = data["status"]
            if final_status in {"completed", "failed"}:
                break
            time.sleep(0.3)

        assert final_status == "completed", f"PostgreSQL queue worker did not complete job: {final_status}"


def test_low_memory_ffmpeg_and_no_local_whisper(monkeypatch, tmp_path):
    from app.services.ai_planner import generate_edit_plan
    from app.services.ffmpeg_renderer import render_video_with_plan
    from app.services.intelligence.transcription import transcribe_video_with_timestamps
    from app.services.media import probe_video_file

    monkeypatch.setattr(settings, "LOW_MEMORY_MODE", True)
    monkeypatch.setattr(settings, "FFMPEG_THREADS", 1)
    monkeypatch.setattr(settings, "FFMPEG_PRESET", "veryfast")
    monkeypatch.setattr(settings, "MAX_OUTPUT_HEIGHT", 720)
    monkeypatch.setattr(settings, "ALLOW_LOCAL_WHISPER", False)
    monkeypatch.setattr(settings, "STT_PROVIDER", "faster_whisper")

    vid = generate_sample_mp4(tmp_path / "lowmem.mp4", duration_sec=3.0)
    segs, provider, warning = transcribe_video_with_timestamps(
        video_path=vid,
        work_dir=tmp_path / "stt",
        duration_sec=3.0,
        has_audio=True,
        language="en",
    )
    assert provider == "local_vad"
    assert warning is not None and "disabled" in warning.lower()
    assert len(segs) >= 1

    plan, _ = generate_edit_plan(
        "Crop to 1:1 square",
        duration_sec=3.0,
        width=1280,
        height=720,
        has_logo=False,
        has_music=False,
    )
    out_path = tmp_path / "lowmem_out.mp4"
    res = render_video_with_plan(
        source_path=vid,
        output_path=out_path,
        work_dir=tmp_path / "work",
        plan=plan,
    )
    assert out_path.is_file()
    meta = probe_video_file(out_path, max_duration_seconds=1200, max_size_bytes=50 * 1024 * 1024)
    assert meta.width == 720 and meta.height == 720
    assert res["output_size_bytes"] > 0


def test_s3_mode_requires_credentials_in_production(monkeypatch):
    monkeypatch.setattr(settings, "S3_MODE", "s3")
    monkeypatch.setattr(settings, "S3_ACCESS_KEY_ID", "")
    monkeypatch.setattr(settings, "S3_SECRET_ACCESS_KEY", "")
    try:
        StorageService()
        assert False, "Expected RuntimeError when S3_MODE=s3 lacks credentials"
    except RuntimeError as exc:
        assert "S3_ACCESS_KEY_ID" in str(exc)


def test_external_postgres_url_normalization():
    from app.config import Settings

    neon_url = "postgresql://user:p%40ss@ep-cool-sky-123.us-east-2.aws.neon.tech/neondb?sslmode=require"
    normalized = Settings.normalize_database_url(neon_url)
    assert normalized == "postgresql+psycopg://user:p%40ss@ep-cool-sky-123.us-east-2.aws.neon.tech/neondb?sslmode=require"

    legacy_url = "postgres://user:pass@host.neon.tech/neondb?sslmode=require"
    assert Settings.normalize_database_url(legacy_url).startswith("postgresql+psycopg://")

