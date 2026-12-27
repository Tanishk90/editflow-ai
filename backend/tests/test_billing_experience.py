import uuid


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _signup(client, prefix: str) -> str:
    email = f"{prefix}_{uuid.uuid4().hex[:8]}@editflow-demo.com"
    resp = client.post(
        "/api/auth/signup",
        json={"email": email, "password": "Password123!", "full_name": f"{prefix.title()} User"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["access_token"]


def test_upgrade_downgrade_cancel_and_renew_flow(client):
    token = _signup(client, "subflow")

    # Free trial cannot be cancelled
    free_cancel = client.post("/api/billing/cancel", headers=_auth_headers(token))
    assert free_cancel.status_code == 400

    # 1. Upgrade: Free Trial -> Starter (499 INR, 60 min)
    chk1 = client.post(
        "/api/billing/checkout",
        headers=_auth_headers(token),
        json={"plan_code": "starter", "payment_mode": "test"},
    )
    assert chk1.status_code == 200
    assert chk1.json()["amount_inr"] == 499
    tx1 = chk1.json()["transaction_id"]

    v1 = client.post(
        "/api/billing/verify",
        headers=_auth_headers(token),
        json={"transaction_id": tx1, "simulate_test_payment": True},
    )
    assert v1.status_code == 200
    assert v1.json()["subscription"]["plan_code"] == "starter"
    assert float(v1.json()["subscription"]["minutes_allowance"]) == 60.0

    # 2. Upgrade: Starter -> Pro (1999 INR, 400 min)
    chk2 = client.post(
        "/api/billing/checkout",
        headers=_auth_headers(token),
        json={"plan_code": "pro", "payment_mode": "test"},
    )
    assert chk2.status_code == 200
    assert chk2.json()["amount_inr"] == 1999
    v2 = client.post(
        "/api/billing/verify",
        headers=_auth_headers(token),
        json={"transaction_id": chk2.json()["transaction_id"], "simulate_test_payment": True},
    )
    assert v2.status_code == 200
    assert v2.json()["subscription"]["plan_code"] == "pro"
    assert float(v2.json()["subscription"]["minutes_allowance"]) == 400.0

    # 3. Cancel at period end -> then Resume via /renew
    cancel_res = client.post("/api/billing/cancel", headers=_auth_headers(token))
    assert cancel_res.status_code == 200
    assert cancel_res.json()["subscription"]["cancel_at_period_end"] is True

    renew_res = client.post("/api/billing/renew", headers=_auth_headers(token))
    assert renew_res.status_code == 200
    assert renew_res.json()["resumed"] is True
    assert renew_res.json()["subscription"]["cancel_at_period_end"] is False

    # 4. Downgrade: Pro -> Starter
    chk3 = client.post(
        "/api/billing/checkout",
        headers=_auth_headers(token),
        json={"plan_code": "starter", "payment_mode": "test"},
    )
    assert chk3.status_code == 200
    v3 = client.post(
        "/api/billing/verify",
        headers=_auth_headers(token),
        json={"transaction_id": chk3.json()["transaction_id"], "simulate_test_payment": True},
    )
    assert v3.status_code == 200
    assert v3.json()["subscription"]["plan_code"] == "starter"

    # 5. Downgrade: Starter -> Free Trial
    dg_free = client.post("/api/billing/downgrade-free", headers=_auth_headers(token))
    assert dg_free.status_code == 200
    assert dg_free.json()["subscription"]["plan_code"] == "free_trial"
    assert dg_free.json()["subscription"]["watermark_enabled"] is True

    # Verify real subscription_history & transactions exist
    me_res = client.get("/api/billing/me", headers=_auth_headers(token))
    assert me_res.status_code == 200
    data = me_res.json()
    assert len(data["subscription_history"]) >= 4
    assert len(data["transactions"]) == 3


def test_duplicate_checkout_and_verify_callbacks(client):
    token = _signup(client, "dup_pay")
    idem = f"idem_{uuid.uuid4().hex}"

    # Two identical checkout calls with same idempotency_key must reuse the same transaction
    c1 = client.post(
        "/api/billing/checkout",
        headers=_auth_headers(token),
        json={"plan_code": "creator", "payment_mode": "test", "idempotency_key": idem},
    )
    c2 = client.post(
        "/api/billing/checkout",
        headers=_auth_headers(token),
        json={"plan_code": "creator", "payment_mode": "test", "idempotency_key": idem},
    )
    assert c1.status_code == 200 and c2.status_code == 200
    assert c1.json()["transaction_id"] == c2.json()["transaction_id"]

    tx_id = c1.json()["transaction_id"]
    # Two verify callbacks for the same transaction must be idempotent
    v1 = client.post(
        "/api/billing/verify",
        headers=_auth_headers(token),
        json={"transaction_id": tx_id, "simulate_test_payment": True},
    )
    v2 = client.post(
        "/api/billing/verify",
        headers=_auth_headers(token),
        json={"transaction_id": tx_id, "simulate_test_payment": True},
    )
    assert v1.status_code == 200 and v2.status_code == 200
    assert v1.json()["subscription"]["id"] == v2.json()["subscription"]["id"]

    me_res = client.get("/api/billing/me", headers=_auth_headers(token)).json()
    assert len(me_res["transactions"]) == 1


def test_invoice_pdf_download_and_user_isolation(client):
    owner_token = _signup(client, "inv_owner")
    other_token = _signup(client, "inv_other")

    chk = client.post(
        "/api/billing/checkout",
        headers=_auth_headers(owner_token),
        json={"plan_code": "starter", "payment_mode": "test"},
    )
    tx_id = chk.json()["transaction_id"]

    # Unpaid transaction has no downloadable invoice yet
    unpaid_inv = client.get(f"/api/billing/transactions/{tx_id}/invoice", headers=_auth_headers(owner_token))
    assert unpaid_inv.status_code == 400

    # Complete payment
    client.post(
        "/api/billing/verify",
        headers=_auth_headers(owner_token),
        json={"transaction_id": tx_id, "simulate_test_payment": True},
    )

    # Owner gets valid PDF invoice
    ok_inv = client.get(f"/api/billing/transactions/{tx_id}/invoice", headers=_auth_headers(owner_token))
    assert ok_inv.status_code == 200
    assert ok_inv.headers["content-type"] == "application/pdf"
    assert ok_inv.content.startswith(b"%PDF-1.4")

    # Another user must be blocked (404)
    blocked_inv = client.get(f"/api/billing/transactions/{tx_id}/invoice", headers=_auth_headers(other_token))
    assert blocked_inv.status_code == 404
