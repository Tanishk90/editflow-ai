import subprocess
import uuid

from pydantic import ValidationError
import pytest

from app.config import settings
from app.schemas import EditPlan, RetainedClip, SubtitleSegment, TimeRange
from app.services.ai_planner import _clamp_plan_to_duration, generate_edit_plan
from app.services.ffmpeg_renderer import render_video_with_plan
from app.services.intelligence.transcription import transcribe_video_with_timestamps
from app.services.media import probe_video_file
from app.worker import process_analysis_job, process_render_job
from tests.generate_sample_video import generate_sample_mp4


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _signup_starter(client, prefix: str = "intel") -> tuple[str, str]:
    email = f"{prefix}_{uuid.uuid4().hex[:8]}@editflow-demo.com"
    resp = client.post(
        "/api/auth/signup",
        json={"email": email, "password": "Password123!", "full_name": "Intel Creator"},
    )
    assert resp.status_code == 201
    token = resp.json()["access_token"]
    user_id = resp.json()["user"]["id"]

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
    return token, user_id


def test_presets_background_analysis_caching_retry_and_smart_render(client, tmp_path):
    presets_res = client.get("/api/projects/presets")
    assert presets_res.status_code == 200
    presets = presets_res.json()["presets"]
    assert any(p["id"] == "reels_viral" for p in presets)

    token, _ = _signup_starter(client, "bg_intel")
    vid = generate_sample_mp4(tmp_path / "creator.mp4", duration_sec=6.0)

    init_res = client.post(
        "/api/projects/upload-init",
        headers=_auth_headers(token),
        json={
            "title": "Reels Preset Flow",
            "filename": "creator.mp4",
            "mime_type": "video/mp4",
            "size_bytes": vid.stat().st_size,
            "prompt": "",
            "preset_id": "reels_viral",
        },
    ).json()
    proj_id = init_res["project_id"]
    client.put(
        init_res["upload_url"].replace(settings.BACKEND_URL.rstrip("/"), ""),
        content=vid.read_bytes(),
        headers={"Content-Type": "video/mp4"},
    )
    comp = client.post(f"/api/projects/{proj_id}/upload-complete", headers=_auth_headers(token))
    assert comp.status_code == 200
    analysis_job_id = comp.json()["analysis_job"]["id"]

    # Run background Video Intelligence analysis job
    process_analysis_job(analysis_job_id)

    analysis_res = client.get(f"/api/projects/{proj_id}/analysis", headers=_auth_headers(token))
    assert analysis_res.status_code == 200
    assert analysis_res.json()["analysis_status"] == "completed"
    assert analysis_res.json()["analysis_json"]["scenes"]

    # Calling /analyze without force=true must return cached analysis (cost optimization)
    cached_res = client.post(f"/api/projects/{proj_id}/analyze", headers=_auth_headers(token))
    assert cached_res.status_code == 200
    assert cached_res.json()["cached"] is True

    # Retry analysis endpoint queues and completes cleanly
    retry_res = client.post(f"/api/projects/{proj_id}/analysis/retry", headers=_auth_headers(token))
    assert retry_res.status_code == 200
    assert retry_res.json()["analysis_job"]["retry_count"] == 1
    process_analysis_job(retry_res.json()["analysis_job"]["id"])

    # Approve and render the intelligence-generated plan
    render_res = client.post(
        f"/api/projects/{proj_id}/renders",
        headers=_auth_headers(token),
        json={"idempotency_key": f"intel_{uuid.uuid4().hex}", "confirm_revision_charge": True},
    )
    assert render_res.status_code == 201
    job_id = render_res.json()["render_job"]["id"]
    process_render_job(job_id)

    status_res = client.get(f"/api/renders/{job_id}", headers=_auth_headers(token)).json()["render_job"]
    assert status_res["status"] == "completed", status_res.get("error_message")
    dl_bytes = client.get(status_res["download_url"].replace(settings.BACKEND_URL.rstrip("/"), "")).content
    out_file = tmp_path / "reels_out.mp4"
    out_file.write_bytes(dl_bytes)
    meta = probe_video_file(out_file, max_duration_seconds=1200, max_size_bytes=500 * 1024 * 1024)
    assert meta.width == 720
    assert meta.height == 1280

    # User isolation: second user cannot access analysis or project
    other_token, _ = _signup_starter(client, "intruder")
    assert client.get(f"/api/projects/{proj_id}/analysis", headers=_auth_headers(other_token)).status_code == 404
    assert client.post(f"/api/projects/{proj_id}/analyze", headers=_auth_headers(other_token)).status_code == 404


def test_transcription_failure_graceful_fallback(monkeypatch, tmp_path):
    vid = generate_sample_mp4(tmp_path / "stt_fail.mp4", duration_sec=4.0)
    monkeypatch.setattr(settings, "STT_PROVIDER", "openai")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-invalid-test-key")

    def boom(*args, **kwargs):
        raise RuntimeError("Simulated Whisper API 503 outage")

    monkeypatch.setattr("app.services.intelligence.transcription._transcribe_with_openai", boom)
    segments, provider, warning = transcribe_video_with_timestamps(
        video_path=vid,
        work_dir=tmp_path / "stt_work",
        duration_sec=4.0,
        has_audio=True,
        language="en",
    )
    assert provider == "local_vad"
    assert warning is not None and "failed" in warning.lower()
    assert len(segments) >= 1


def test_incorrect_timestamps_validation_and_clamping():
    # Schema rejects inverted timestamps
    with pytest.raises(ValidationError):
        TimeRange(start_sec=5.0, end_sec=3.0)
    with pytest.raises(ValidationError):
        RetainedClip(start_sec=10.0, end_sec=10.0)
    with pytest.raises(ValidationError):
        SubtitleSegment(start_sec=4.0, end_sec=2.0, text="bad")

    # Planner clamps out-of-bounds timestamps cleanly to video duration
    plan = EditPlan(
        retained_clips=[
            RetainedClip(start_sec=0.0, end_sec=999.0, reason="Clamped clip"),
            RetainedClip(start_sec=500.0, end_sec=600.0, reason="Completely past end"),
        ],
        subtitles={"enabled": True, "segments": [SubtitleSegment(start_sec=1.0, end_sec=500.0, text="Hello")]},
    )
    clamped = _clamp_plan_to_duration(plan, duration_sec=12.0)
    assert len(clamped.retained_clips) == 1
    assert clamped.retained_clips[0].end_sec == 12.0
    assert clamped.subtitles.segments[0].end_sec == 12.0


def test_empty_editing_plan_and_missing_audio_render(tmp_path):
    silent_vid = tmp_path / "silent_src.mp4"
    subprocess.run(
        [
            settings.FFMPEG_BIN,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=3:size=640x360:rate=24",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(silent_vid),
        ],
        check=True,
        capture_output=True,
    )
    # Empty EditPlan (all defaults, zero edits) must render cleanly even with missing audio
    empty_plan, _ = generate_edit_plan("", duration_sec=3.0, width=640, height=360, has_logo=False, has_music=False)
    out_path = tmp_path / "empty_rendered.mp4"
    res = render_video_with_plan(
        source_path=silent_vid,
        output_path=out_path,
        work_dir=tmp_path / "render_work",
        plan=empty_plan,
    )
    assert out_path.is_file()
    assert res["output_duration_seconds"] >= 2.5


def test_concurrent_job_limit_enforcement(client, tmp_path):
    token, _ = _signup_starter(client, "concur")
    vid = generate_sample_mp4(tmp_path / "concur.mp4", duration_sec=4.0)

    init_res = client.post(
        "/api/projects/upload-init",
        headers=_auth_headers(token),
        json={
            "title": "Concurrency Test",
            "filename": "concur.mp4",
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

    # Enqueue up to MAX_CONCURRENT_JOBS_PER_USER (default 2) without running worker
    for i in range(settings.MAX_CONCURRENT_JOBS_PER_USER):
        r = client.post(
            f"/api/projects/{proj_id}/renders",
            headers=_auth_headers(token),
            json={"idempotency_key": f"concur_{i}_{uuid.uuid4().hex}", "confirm_revision_charge": True},
        )
        assert r.status_code == 201, r.text

    # Next concurrent job must be rejected with 429
    over_limit = client.post(
        f"/api/projects/{proj_id}/renders",
        headers=_auth_headers(token),
        json={"idempotency_key": f"concur_over_{uuid.uuid4().hex}", "confirm_revision_charge": True},
    )
    assert over_limit.status_code == 429
    assert "Concurrent render limit reached" in over_limit.json()["detail"]
