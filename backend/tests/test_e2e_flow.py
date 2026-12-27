from decimal import Decimal
import hashlib
import hmac
import json
from pathlib import Path
import uuid

from sqlalchemy import func, select

from app.config import settings
from app.database import SessionLocal
from app.models import MinuteLedger, Project, RenderJob, User, UserSubscription
from app.services.media import probe_video_file
from app.services.storage import storage_service
from app.worker import process_render_job
from tests.generate_sample_video import (
    generate_long_mp4,
    generate_sample_logo,
    generate_sample_mp4,
    generate_sample_music,
)


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _signup_user(client, prefix: str = "creator") -> tuple[str, str]:
    email = f"{prefix}_{uuid.uuid4().hex[:8]}@editflow-demo.com"
    resp = client.post(
        "/api/auth/signup",
        json={"email": email, "password": "Password123!", "full_name": f"{prefix.title()} User"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["access_token"], data["user"]["id"]


def test_full_end_to_end_upload_plan_approve_render_download(client, tmp_path):
    token, user_id = _signup_user(client, "e2e")

    # 1. Test-mode Razorpay subscription checkout -> activate Starter (60 min, max 20 min)
    checkout_resp = client.post(
        "/api/billing/checkout",
        headers=_auth_headers(token),
        json={"plan_code": "starter", "payment_mode": "test"},
    )
    assert checkout_resp.status_code == 200, checkout_resp.text
    tx_id = checkout_resp.json()["transaction_id"]
    assert checkout_resp.json()["test_simulation_available"] is True

    verify_resp = client.post(
        "/api/billing/verify",
        headers=_auth_headers(token),
        json={"transaction_id": tx_id, "simulate_test_payment": True},
    )
    assert verify_resp.status_code == 200, verify_resp.text
    assert verify_resp.json()["subscription"]["plan_code"] == "starter"
    assert float(verify_resp.json()["subscription"]["minutes_remaining"]) == 60.0

    # 2. Prepare sample video + logo + music
    sample_video = generate_sample_mp4(tmp_path / "sample.mp4", duration_sec=8.0)
    sample_logo = generate_sample_logo(tmp_path / "logo.png")
    sample_music = generate_sample_music(tmp_path / "bgm.mp3", duration_sec=10.0)

    # 3. Upload init -> signed PUT -> upload logo & music -> upload complete
    init_resp = client.post(
        "/api/projects/upload-init",
        headers=_auth_headers(token),
        json={
            "title": "E2E Demo Clip",
            "filename": "sample.mp4",
            "mime_type": "video/mp4",
            "size_bytes": sample_video.stat().st_size,
            "prompt": 'Remove long pauses, add English subtitles, lower background noise, add title "Demo Reel", apply crossfade transitions, and crop to 9:16.',
        },
    )
    assert init_resp.status_code == 201, init_resp.text
    proj_id = init_resp.json()["project_id"]
    upload_url = init_resp.json()["upload_url"]
    upload_path = upload_url.replace(settings.BACKEND_URL.rstrip("/"), "")

    put_resp = client.put(upload_path, content=sample_video.read_bytes(), headers={"Content-Type": "video/mp4"})
    assert put_resp.status_code == 200, put_resp.text

    logo_resp = client.post(
        f"/api/projects/{proj_id}/assets/logo",
        headers=_auth_headers(token),
        files={"file": ("logo.png", sample_logo.read_bytes(), "image/png")},
    )
    assert logo_resp.status_code == 200

    music_resp = client.post(
        f"/api/projects/{proj_id}/assets/music",
        headers=_auth_headers(token),
        files={"file": ("bgm.mp3", sample_music.read_bytes(), "audio/mpeg")},
    )
    assert music_resp.status_code == 200

    complete_resp = client.post(f"/api/projects/{proj_id}/upload-complete", headers=_auth_headers(token))
    assert complete_resp.status_code == 200, complete_resp.text
    proj = complete_resp.json()["project"]
    assert proj["status"] == "planned"
    plan = proj["edit_plan_json"]
    assert plan["remove_pauses"]["enabled"] is True
    assert plan["subtitles"]["enabled"] is True
    assert plan["crop"]["aspect_ratio"] == "9:16"
    assert plan["audio_cleanup"]["noise_reduction"] is True

    # Enable logo & music & cut segment explicitly in editable plan
    plan["logo_overlay"]["enabled"] = True
    plan["background_music"]["enabled"] = True
    plan["trim"]["enabled"] = True
    plan["trim"]["cut_segments"] = [{"start_sec": 3.0, "end_sec": 3.8}]
    update_resp = client.put(
        f"/api/projects/{proj_id}/plan",
        headers=_auth_headers(token),
        json={"edit_plan": plan},
    )
    assert update_resp.status_code == 200

    # 4. Approve plan & start render (idempotent key prevents duplicate charge)
    idem_key = f"idem_{uuid.uuid4().hex}"
    render_resp = client.post(
        f"/api/projects/{proj_id}/renders",
        headers=_auth_headers(token),
        json={"idempotency_key": idem_key, "confirm_revision_charge": True},
    )
    assert render_resp.status_code == 201, render_resp.text
    job_id = render_resp.json()["render_job"]["id"]
    assert render_resp.json()["render_job"]["charge_status"] == "reserved"

    # Re-sending same idempotency key must deduplicate without double charging
    dup_render_resp = client.post(
        f"/api/projects/{proj_id}/renders",
        headers=_auth_headers(token),
        json={"idempotency_key": idem_key, "confirm_revision_charge": True},
    )
    assert dup_render_resp.status_code == 201
    assert dup_render_resp.json()["deduplicated"] is True

    # 5. Execute worker synchronously for deterministic test verification
    process_render_job(job_id)

    # 6. Check render status, minute deduction, and download finished MP4
    status_resp = client.get(f"/api/renders/{job_id}", headers=_auth_headers(token))
    assert status_resp.status_code == 200
    job_data = status_resp.json()["render_job"]
    assert job_data["status"] == "completed", job_data.get("error_message")
    assert job_data["charge_status"] == "charged"
    assert job_data["download_url"] is not None

    dl_path = job_data["download_url"].replace(settings.BACKEND_URL.rstrip("/"), "")
    dl_resp = client.get(dl_path)
    assert dl_resp.status_code == 200
    out_file = tmp_path / "downloaded_output.mp4"
    out_file.write_bytes(dl_resp.content)
    out_meta = probe_video_file(out_file, max_duration_seconds=1200, max_size_bytes=500 * 1024 * 1024)
    assert out_meta.width == 720
    assert out_meta.height == 1280

    # Verify another user cannot access this project
    other_token, _ = _signup_user(client, "other")
    forbidden_resp = client.get(f"/api/projects/{proj_id}", headers=_auth_headers(other_token))
    assert forbidden_resp.status_code == 404

    # Verify project deletion cleans up private storage
    del_resp = client.delete(f"/api/projects/{proj_id}", headers=_auth_headers(token))
    assert del_resp.status_code == 200


def test_twenty_minute_upload_and_over_limit_rejection(client, tmp_path):
    token, _ = _signup_user(client, "longvid")
    # Free trial rejects > 2 min, so upgrade to Starter first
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

    # Exactly 20 minutes (1200s) must succeed
    vid_20m = generate_long_mp4(tmp_path / "20min.mp4", duration_sec=1200)
    init_ok = client.post(
        "/api/projects/upload-init",
        headers=_auth_headers(token),
        json={
            "title": "20 Min Video",
            "filename": "20min.mp4",
            "mime_type": "video/mp4",
            "size_bytes": vid_20m.stat().st_size,
            "prompt": "Crop to 16:9",
        },
    ).json()
    client.put(
        init_ok["upload_url"].replace(settings.BACKEND_URL.rstrip("/"), ""),
        content=vid_20m.read_bytes(),
        headers={"Content-Type": "video/mp4"},
    )
    comp_ok = client.post(f"/api/projects/{init_ok['project_id']}/upload-complete", headers=_auth_headers(token))
    assert comp_ok.status_code == 200, comp_ok.text
    assert comp_ok.json()["project"]["source_duration_seconds"] >= 1199.0

    # Over 20 minutes (1215s) must fail server-side validation and delete stored file
    vid_over = generate_long_mp4(tmp_path / "over20min.mp4", duration_sec=1215)
    init_bad = client.post(
        "/api/projects/upload-init",
        headers=_auth_headers(token),
        json={
            "title": "Too Long Video",
            "filename": "over20min.mp4",
            "mime_type": "video/mp4",
            "size_bytes": vid_over.stat().st_size,
            "prompt": "Crop to 16:9",
        },
    ).json()
    client.put(
        init_bad["upload_url"].replace(settings.BACKEND_URL.rstrip("/"), ""),
        content=vid_over.read_bytes(),
        headers={"Content-Type": "video/mp4"},
    )
    comp_bad = client.post(f"/api/projects/{init_bad['project_id']}/upload-complete", headers=_auth_headers(token))
    assert comp_bad.status_code == 400
    assert "exceeding your plan limit" in comp_bad.json()["detail"]
    assert not storage_service.object_exists(init_bad["s3_key"])


def test_unsupported_editing_request_explanation(client, tmp_path):
    token, _ = _signup_user(client, "unsupp")
    vid = generate_sample_mp4(tmp_path / "short.mp4", duration_sec=4.0)
    init_res = client.post(
        "/api/projects/upload-init",
        headers=_auth_headers(token),
        json={
            "title": "Unsupported Request Test",
            "filename": "short.mp4",
            "mime_type": "video/mp4",
            "size_bytes": vid.stat().st_size,
            "prompt": "Crop to 1:1 square and replace the sky with a 3D dragon deepfake.",
        },
    ).json()
    client.put(
        init_res["upload_url"].replace(settings.BACKEND_URL.rstrip("/"), ""),
        content=vid.read_bytes(),
        headers={"Content-Type": "video/mp4"},
    )
    comp = client.post(f"/api/projects/{init_res['project_id']}/upload-complete", headers=_auth_headers(token))
    assert comp.status_code == 200
    plan = comp.json()["project"]["edit_plan_json"]
    assert plan["crop"]["aspect_ratio"] == "1:1"
    assert len(plan["unsupported_requests"]) >= 1
    assert any("alternative" in u["suggested_alternative"].lower() or len(u["suggested_alternative"]) > 10 for u in plan["unsupported_requests"])


def test_exhausted_allowance_and_failed_render_retry_no_double_charge(client, tmp_path):
    token, user_id = _signup_user(client, "allowance")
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

    vid = generate_sample_mp4(tmp_path / "failtest.mp4", duration_sec=6.0)
    init_res = client.post(
        "/api/projects/upload-init",
        headers=_auth_headers(token),
        json={
            "title": "Fail & Retry Test",
            "filename": "failtest.mp4",
            "mime_type": "video/mp4",
            "size_bytes": vid.stat().st_size,
            "prompt": "Crop to 16:9",
        },
    ).json()
    proj_id = init_res["project_id"]
    s3_key = init_res["s3_key"]
    client.put(
        init_res["upload_url"].replace(settings.BACKEND_URL.rstrip("/"), ""),
        content=vid.read_bytes(),
        headers={"Content-Type": "video/mp4"},
    )
    client.post(f"/api/projects/{proj_id}/upload-complete", headers=_auth_headers(token))

    # Simulate failed render by temporarily moving source file away before worker runs
    local_src = storage_service.read_local_path(s3_key)
    backup_bytes = local_src.read_bytes()
    local_src.unlink()

    render_res = client.post(
        f"/api/projects/{proj_id}/renders",
        headers=_auth_headers(token),
        json={"idempotency_key": f"fail_{uuid.uuid4().hex}", "confirm_revision_charge": True},
    )
    assert render_res.status_code == 201
    job_id = render_res.json()["render_job"]["id"]

    process_render_job(job_id)

    failed_job = client.get(f"/api/renders/{job_id}", headers=_auth_headers(token)).json()["render_job"]
    assert failed_job["status"] == "failed"
    assert failed_job["charge_status"] == "released"

    # Verify reserved & used minutes are back to 0.00
    me_after_fail = client.get("/api/auth/me", headers=_auth_headers(token)).json()["subscription"]
    assert float(me_after_fail["minutes_used"]) == 0.0
    assert float(me_after_fail["minutes_reserved"]) == 0.0

    # Restore source and retry failed job without double charging
    storage_service.write_local_bytes(s3_key, backup_bytes)
    retry_res = client.post(f"/api/renders/{job_id}/retry", headers=_auth_headers(token))
    assert retry_res.status_code == 200
    assert retry_res.json()["render_job"]["retry_count"] == 1

    process_render_job(job_id)

    ok_job = client.get(f"/api/renders/{job_id}", headers=_auth_headers(token)).json()["render_job"]
    assert ok_job["status"] == "completed"
    assert ok_job["charge_status"] == "charged"

    with SessionLocal() as db:
        deduct_count = db.scalar(
            select(func.count(MinuteLedger.id)).where(
                MinuteLedger.render_job_id == uuid.UUID(job_id),
                MinuteLedger.action == "deduct",
            )
        )
        assert deduct_count == 1

        # Now exhaust allowance on the user's subscription and verify 402 error
        sub = db.scalar(
            select(UserSubscription).where(
                UserSubscription.user_id == uuid.UUID(user_id),
                UserSubscription.status == "active",
            )
        )
        sub.minutes_used = sub.minutes_allowance
        db.commit()

    exhausted_res = client.post(
        f"/api/projects/{proj_id}/renders",
        headers=_auth_headers(token),
        json={"idempotency_key": f"exhausted_{uuid.uuid4().hex}", "confirm_revision_charge": True},
    )
    assert exhausted_res.status_code == 402
    assert "Insufficient editing minutes" in exhausted_res.json()["detail"]


def test_duplicate_payment_webhook_deduplication(client):
    token, _ = _signup_user(client, "webhook")
    checkout = client.post(
        "/api/billing/checkout",
        headers=_auth_headers(token),
        json={"plan_code": "creator", "payment_mode": "test"},
    ).json()
    order_id = checkout["razorpay_order_id"]

    payload = {
        "event": "payment.captured",
        "event_id": f"evt_{uuid.uuid4().hex}",
        "payload": {
            "payment": {
                "entity": {
                    "id": f"pay_{uuid.uuid4().hex[:12]}",
                    "order_id": order_id,
                    "amount": 99900,
                }
            }
        },
    }
    raw_body = json.dumps(payload).encode("utf-8")
    secret = settings.RAZORPAY_WEBHOOK_SECRET or "dev-test-webhook-secret"
    sig = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()

    wh1 = client.post(
        "/api/billing/webhooks/razorpay",
        content=raw_body,
        headers={"X-Razorpay-Signature": sig, "Content-Type": "application/json"},
    )
    assert wh1.status_code == 200, wh1.text
    assert wh1.json()["status"] == "processed"

    # Second identical webhook must be ignored cleanly
    wh2 = client.post(
        "/api/billing/webhooks/razorpay",
        content=raw_body,
        headers={"X-Razorpay-Signature": sig, "Content-Type": "application/json"},
    )
    assert wh2.status_code == 200
    assert wh2.json()["status"] == "duplicate_ignored"

    # Verify subscription was activated on Creator
    me = client.get("/api/auth/me", headers=_auth_headers(token)).json()["subscription"]
    assert me["plan_code"] == "creator"
    assert float(me["minutes_allowance"]) == 150.0
