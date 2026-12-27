from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import uuid

from fastapi import HTTPException, status
import razorpay
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    MinuteLedger,
    PaymentTransaction,
    RenderJob,
    SubscriptionPlan,
    User,
    UserSubscription,
    WebhookEvent,
)
from app.security import verify_razorpay_signature


DEFAULT_PLANS = [
    {
        "code": "free_trial",
        "name": "Free Trial",
        "description": "One watermarked preview, up to 2 minutes",
        "price_inr": 0,
        "monthly_minutes": Decimal("2.00"),
        "max_video_seconds": 120,
        "max_renders_per_period": 1,
        "watermark_enabled": True,
        "sort_order": 0,
    },
    {
        "code": "starter",
        "name": "Starter",
        "description": "60 editing minutes per month, videos up to 20 minutes, no watermark",
        "price_inr": 499,
        "monthly_minutes": Decimal("60.00"),
        "max_video_seconds": 1200,
        "max_renders_per_period": None,
        "watermark_enabled": False,
        "sort_order": 1,
    },
    {
        "code": "creator",
        "name": "Creator",
        "description": "150 editing minutes per month, videos up to 20 minutes, priority queue",
        "price_inr": 999,
        "monthly_minutes": Decimal("150.00"),
        "max_video_seconds": 1200,
        "max_renders_per_period": None,
        "watermark_enabled": False,
        "sort_order": 2,
    },
    {
        "code": "pro",
        "name": "Pro",
        "description": "400 editing minutes per month, videos up to 20 minutes, high-volume studio",
        "price_inr": 1999,
        "monthly_minutes": Decimal("400.00"),
        "max_video_seconds": 1200,
        "max_renders_per_period": None,
        "watermark_enabled": False,
        "sort_order": 3,
    },
]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def seed_subscription_plans(db: Session) -> None:
    for item in DEFAULT_PLANS:
        existing = db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.code == item["code"]))
        if not existing:
            db.add(SubscriptionPlan(**item))
    db.commit()


def calculate_charge_minutes(duration_seconds: float) -> Decimal:
    raw = Decimal(str(max(0.01, duration_seconds))) / Decimal("60")
    return raw.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def ensure_user_subscription(db: Session, user: User) -> UserSubscription:
    seed_subscription_plans(db)
    active = db.scalar(
        select(UserSubscription)
        .where(
            UserSubscription.user_id == user.id,
            UserSubscription.status == "active",
        )
        .order_by(UserSubscription.created_at.desc())
    )
    if active:
        return active

    free_plan = db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.code == "free_trial"))
    now = utcnow()
    sub = UserSubscription(
        user_id=user.id,
        plan_id=free_plan.id,
        status="active",
        payment_mode=settings.RAZORPAY_MODE,
        current_period_start=now,
        current_period_end=now + timedelta(days=30),
        minutes_allowance=free_plan.monthly_minutes,
        minutes_used=Decimal("0.00"),
        minutes_reserved=Decimal("0.00"),
        renders_completed=0,
    )
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return sub


def get_subscription_summary(db: Session, user: User) -> dict:
    sub = ensure_user_subscription(db, user)
    plan = db.get(SubscriptionPlan, sub.plan_id)
    remaining = max(Decimal("0.00"), sub.minutes_allowance - sub.minutes_used - sub.minutes_reserved)
    return {
        "id": sub.id,
        "plan_code": plan.code,
        "plan_name": plan.name,
        "plan_price_inr": plan.price_inr,
        "plan_sort_order": plan.sort_order,
        "status": sub.status,
        "payment_mode": sub.payment_mode,
        "current_period_start": sub.current_period_start,
        "current_period_end": sub.current_period_end,
        "cancel_at_period_end": sub.cancel_at_period_end,
        "minutes_allowance": sub.minutes_allowance,
        "minutes_used": sub.minutes_used,
        "minutes_reserved": sub.minutes_reserved,
        "minutes_remaining": remaining,
        "renders_completed": sub.renders_completed,
        "max_video_seconds": plan.max_video_seconds,
        "watermark_enabled": plan.watermark_enabled,
        "export_resolution": "720p Watermarked Preview" if plan.watermark_enabled else "1080p Full HD MP4",
    }


def reserve_minutes_for_render(
    db: Session,
    user: User,
    source_duration_seconds: float,
    job: RenderJob,
) -> UserSubscription:
    now = utcnow()
    sub = db.scalar(
        select(UserSubscription)
        .where(
            UserSubscription.user_id == user.id,
            UserSubscription.status == "active",
        )
        .order_by(UserSubscription.created_at.desc())
        .with_for_update()
    )
    if not sub or sub.current_period_end < now:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="No active subscription found for your account. Please subscribe or renew a plan.",
        )

    plan = db.get(SubscriptionPlan, sub.plan_id)
    if source_duration_seconds > plan.max_video_seconds:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Video duration ({round(source_duration_seconds / 60, 2)} min) exceeds your "
                f"{plan.name} limit of {round(plan.max_video_seconds / 60, 1)} minutes. Upgrade to a paid plan for 20-minute videos."
            ),
        )

    # Check concurrent active jobs limit
    active_count = db.scalar(
        select(func.count(RenderJob.id)).where(
            RenderJob.user_id == user.id,
            RenderJob.status.in_(["queued", "processing"]),
        )
    ) or 0
    if active_count >= settings.MAX_CONCURRENT_JOBS_PER_USER:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Concurrent render limit reached ({settings.MAX_CONCURRENT_JOBS_PER_USER} active jobs). Wait for a job to finish.",
        )

    # Check free trial 1-render cap
    if plan.max_renders_per_period is not None:
        active_reserved_jobs = db.scalar(
            select(func.count(RenderJob.id)).where(
                RenderJob.subscription_id == sub.id,
                RenderJob.charge_status == "reserved",
            )
        ) or 0
        if sub.renders_completed + active_reserved_jobs >= plan.max_renders_per_period:
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail="Your Free Trial preview render has been used. Upgrade to Starter, Creator, or Pro to continue rendering.",
            )

    minutes_needed = calculate_charge_minutes(source_duration_seconds)
    available = sub.minutes_allowance - sub.minutes_used - sub.minutes_reserved
    if available < minutes_needed:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"Insufficient editing minutes: this render requires {minutes_needed} min, "
                f"but only {max(Decimal('0.00'), available)} min remain on your {plan.name} plan."
            ),
        )

    sub.minutes_reserved = sub.minutes_reserved + minutes_needed
    job.subscription_id = sub.id
    job.minutes_charged = minutes_needed
    job.charge_status = "reserved"
    job.watermarked = plan.watermark_enabled
    job.estimated_cost_inr = (
        minutes_needed * Decimal(str(settings.ESTIMATED_COST_PER_RENDER_MINUTE_INR))
    ).quantize(Decimal("0.01"))

    db.add(job)
    db.flush()
    db.add(
        MinuteLedger(
            user_id=user.id,
            subscription_id=sub.id,
            render_job_id=job.id,
            action="reserve",
            minutes_delta=minutes_needed,
            note=f"Reserved {minutes_needed} min for render job {job.id}",
        )
    )
    return sub


def finalize_job_minutes(db: Session, job_id: uuid.UUID) -> None:
    job = db.scalar(select(RenderJob).where(RenderJob.id == job_id).with_for_update())
    if not job or job.charge_status == "charged":
        return

    existing_deduct = db.scalar(
        select(MinuteLedger).where(
            MinuteLedger.render_job_id == job.id,
            MinuteLedger.action == "deduct",
        )
    )
    if existing_deduct:
        job.charge_status = "charged"
        return

    sub = db.scalar(select(UserSubscription).where(UserSubscription.id == job.subscription_id).with_for_update())
    if not sub:
        return

    if job.charge_status == "reserved":
        sub.minutes_reserved = max(Decimal("0.00"), sub.minutes_reserved - job.minutes_charged)
    sub.minutes_used = sub.minutes_used + job.minutes_charged
    sub.renders_completed = sub.renders_completed + 1
    job.charge_status = "charged"

    db.add(
        MinuteLedger(
            user_id=job.user_id,
            subscription_id=sub.id,
            render_job_id=job.id,
            action="deduct",
            minutes_delta=job.minutes_charged,
            note=f"Charged {job.minutes_charged} min on successful render",
        )
    )


def release_job_minutes(db: Session, job_id: uuid.UUID, reason: str = "Render failed") -> None:
    job = db.scalar(select(RenderJob).where(RenderJob.id == job_id).with_for_update())
    if not job or job.charge_status != "reserved":
        return

    sub = db.scalar(select(UserSubscription).where(UserSubscription.id == job.subscription_id).with_for_update())
    if sub:
        sub.minutes_reserved = max(Decimal("0.00"), sub.minutes_reserved - job.minutes_charged)

    job.charge_status = "released"
    db.add(
        MinuteLedger(
            user_id=job.user_id,
            subscription_id=job.subscription_id,
            render_job_id=job.id,
            action="release",
            minutes_delta=-job.minutes_charged,
            note=f"Released reserved minutes: {reason[:180]}",
        )
    )


def _get_razorpay_client() -> razorpay.Client | None:
    if settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET:
        return razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))
    return None


def activate_paid_subscription(
    db: Session,
    user: User,
    plan: SubscriptionPlan,
    payment_mode: str,
    razorpay_subscription_id: str | None = None,
) -> UserSubscription:
    now = utcnow()
    existing_active = db.scalars(
        select(UserSubscription).where(
            UserSubscription.user_id == user.id,
            UserSubscription.status == "active",
        )
    ).all()
    for old_sub in existing_active:
        old_sub.status = "expired"

    new_sub = UserSubscription(
        user_id=user.id,
        plan_id=plan.id,
        status="active",
        payment_mode=payment_mode,
        razorpay_subscription_id=razorpay_subscription_id,
        current_period_start=now,
        current_period_end=now + timedelta(days=30),
        cancel_at_period_end=False,
        minutes_allowance=plan.monthly_minutes,
        minutes_used=Decimal("0.00"),
        minutes_reserved=Decimal("0.00"),
        renders_completed=0,
    )
    db.add(new_sub)
    db.flush()
    return new_sub


def create_checkout(
    db: Session,
    user: User,
    plan_code: str,
    requested_mode: str | None = None,
    idempotency_key: str | None = None,
) -> dict:
    seed_subscription_plans(db)
    plan = db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.code == plan_code, SubscriptionPlan.is_active == True))  # noqa: E712
    if not plan:
        raise HTTPException(status_code=404, detail="Subscription plan not found")
    if plan.code == "free_trial":
        raise HTTPException(status_code=400, detail="Free trial does not require checkout")

    payment_mode = requested_mode or settings.RAZORPAY_MODE
    if payment_mode == "live" and settings.RAZORPAY_MODE != "live":
        raise HTTPException(status_code=400, detail="Live payments are disabled in this environment (RAZORPAY_MODE=test)")

    if idempotency_key:
        existing_tx = db.scalar(
            select(PaymentTransaction).where(
                PaymentTransaction.user_id == user.id,
                PaymentTransaction.plan_code == plan.code,
                PaymentTransaction.metadata_json["idempotency_key"].astext == idempotency_key,
            )
        )
        if existing_tx:
            return {
                "transaction_id": existing_tx.id,
                "plan_code": plan.code,
                "plan_name": plan.name,
                "amount_inr": existing_tx.amount_inr,
                "currency": existing_tx.currency,
                "payment_mode": existing_tx.payment_mode,
                "provider": existing_tx.provider,
                "razorpay_key_id": settings.RAZORPAY_KEY_ID or None,
                "razorpay_order_id": existing_tx.razorpay_order_id,
                "razorpay_subscription_id": existing_tx.razorpay_subscription_id,
                "test_simulation_available": existing_tx.payment_mode == "test" and existing_tx.provider == "razorpay_test_sim",
            }

    client = _get_razorpay_client()
    order_id: str | None = None
    provider = "razorpay"

    if client:
        order = client.order.create(
            {
                "amount": plan.price_inr * 100,
                "currency": "INR",
                "receipt": f"ef_{str(user.id)[:8]}_{int(utcnow().timestamp())}",
                "notes": {
                    "user_id": str(user.id),
                    "plan_code": plan.code,
                    "payment_mode": payment_mode,
                },
            }
        )
        order_id = order["id"]
    else:
        if payment_mode != "test":
            raise HTTPException(status_code=503, detail="Razorpay live credentials are not configured on the server")
        provider = "razorpay_test_sim"
        order_id = f"order_test_{uuid.uuid4().hex[:14]}"

    meta = {"plan_name": plan.name}
    if idempotency_key:
        meta["idempotency_key"] = idempotency_key

    tx = PaymentTransaction(
        user_id=user.id,
        plan_code=plan.code,
        amount_inr=plan.price_inr,
        currency="INR",
        payment_mode=payment_mode,
        provider=provider,
        razorpay_order_id=order_id,
        status="created",
        metadata_json=meta,
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)

    return {
        "transaction_id": tx.id,
        "plan_code": plan.code,
        "plan_name": plan.name,
        "amount_inr": plan.price_inr,
        "currency": "INR",
        "payment_mode": payment_mode,
        "provider": provider,
        "razorpay_key_id": settings.RAZORPAY_KEY_ID or None,
        "razorpay_order_id": order_id,
        "razorpay_subscription_id": None,
        "test_simulation_available": payment_mode == "test" and client is None,
    }


def downgrade_to_free_plan(db: Session, user: User) -> UserSubscription:
    sub = ensure_user_subscription(db, user)
    current_plan = db.get(SubscriptionPlan, sub.plan_id)
    if current_plan.code == "free_trial":
        return sub

    free_plan = db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.code == "free_trial"))
    now = utcnow()
    sub.status = "cancelled"
    sub.cancel_at_period_end = True

    new_sub = UserSubscription(
        user_id=user.id,
        plan_id=free_plan.id,
        status="active",
        payment_mode=sub.payment_mode,
        current_period_start=now,
        current_period_end=now + timedelta(days=30),
        cancel_at_period_end=False,
        minutes_allowance=free_plan.monthly_minutes,
        minutes_used=Decimal("0.00"),
        minutes_reserved=Decimal("0.00"),
        renders_completed=0,
    )
    db.add(new_sub)
    db.commit()
    db.refresh(new_sub)
    return new_sub


def generate_invoice_pdf_bytes(tx: PaymentTransaction, user: User, plan_name: str) -> bytes:
    """Build a valid single-page PDF invoice from real transaction & user records."""
    def esc(text: str) -> str:
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    lines = [
        ("EditFlow AI - Tax Invoice / Payment Receipt", 18, 750),
        (f"Invoice ID: EF-{str(tx.id)[:8].upper()}", 11, 715),
        (f"Date (UTC): {tx.created_at.strftime('%Y-%m-%d %H:%M:%S UTC')}", 11, 697),
        (f"Payment Mode: {tx.payment_mode.upper()} ({tx.provider})", 11, 679),
        (f"Status: {tx.status.upper()}", 11, 661),
        ("------------------------------------------------------------------", 11, 640),
        (f"Billed To: {user.full_name} ({user.email})", 11, 618),
        (f"Plan: {plan_name} ({tx.plan_code})", 11, 598),
        (f"Order Reference: {tx.razorpay_order_id or 'N/A'}", 11, 578),
        (f"Payment Reference: {tx.razorpay_payment_id or 'Pending'}", 11, 558),
        ("------------------------------------------------------------------", 11, 536),
        (f"Total Paid: INR {tx.amount_inr}.00 ({tx.currency})", 14, 510),
        ("Thank you for creating with EditFlow AI.", 10, 470),
    ]
    stream_cmds = ["BT"]
    for txt, size, y in lines:
        stream_cmds.append(f"/F1 {size} Tf 1 0 0 1 54 {y} Tm ({esc(txt)}) Tj")
    stream_cmds.append("ET")
    content_bytes = "\n".join(stream_cmds).encode("latin-1", errors="replace")

    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(content_bytes)} >> stream\n".encode("ascii") + content_bytes + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(pdf)


def verify_checkout_and_activate(
    db: Session,
    user: User,
    transaction_id: uuid.UUID,
    razorpay_payment_id: str | None,
    razorpay_order_id: str | None,
    razorpay_signature: str | None,
    simulate_test_payment: bool,
) -> UserSubscription:
    tx = db.scalar(
        select(PaymentTransaction)
        .where(PaymentTransaction.id == transaction_id, PaymentTransaction.user_id == user.id)
        .with_for_update()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Payment transaction not found")

    if tx.status == "paid" and tx.subscription_id:
        existing_sub = db.get(UserSubscription, tx.subscription_id)
        if existing_sub:
            return existing_sub

    if tx.provider == "razorpay_test_sim":
        if tx.payment_mode != "test" or not simulate_test_payment:
            raise HTTPException(status_code=400, detail="Test simulation flag required for local test checkout")
        tx.razorpay_payment_id = f"pay_test_{uuid.uuid4().hex[:14]}"
    else:
        if not (razorpay_payment_id and razorpay_order_id and razorpay_signature):
            raise HTTPException(status_code=400, detail="Missing Razorpay verification fields")
        if razorpay_order_id != tx.razorpay_order_id:
            raise HTTPException(status_code=400, detail="Order ID mismatch")
        expected_body = f"{razorpay_order_id}|{razorpay_payment_id}".encode("utf-8")
        if not verify_razorpay_signature(expected_body, razorpay_signature, settings.RAZORPAY_KEY_SECRET):
            tx.status = "failed"
            db.commit()
            raise HTTPException(status_code=400, detail="Invalid Razorpay payment signature")
        tx.razorpay_payment_id = razorpay_payment_id

    plan = db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.code == tx.plan_code))
    sub = activate_paid_subscription(
        db,
        user=user,
        plan=plan,
        payment_mode=tx.payment_mode,
        razorpay_subscription_id=tx.razorpay_subscription_id,
    )
    tx.subscription_id = sub.id
    tx.status = "paid"
    db.commit()
    db.refresh(sub)
    return sub


def handle_razorpay_webhook(
    db: Session,
    raw_body: bytes,
    signature: str | None,
    payload: dict,
    header_event_id: str | None = None,
) -> dict:
    secret = settings.RAZORPAY_WEBHOOK_SECRET
    if not secret:
        if settings.RAZORPAY_MODE == "test" and settings.APP_ENV in {"development", "test"}:
            secret = "dev-test-webhook-secret"
        else:
            raise HTTPException(status_code=503, detail="Webhook secret is not configured")

    if not signature or not verify_razorpay_signature(raw_body, signature, secret):
        raise HTTPException(status_code=400, detail="Invalid webhook signature")

    payload_hash = hashlib.sha256(raw_body).hexdigest()
    event_id = header_event_id or payload.get("event_id") or payload_hash
    event_type = str(payload.get("event") or "unknown")
    mode = "live" if payload.get("account_id") and settings.RAZORPAY_MODE == "live" else "test"

    # Idempotency check: prevent duplicate webhook processing
    existing = db.scalar(select(WebhookEvent).where(WebhookEvent.event_id == event_id))
    if existing:
        return {"status": "duplicate_ignored", "event_id": event_id}

    try:
        wh = WebhookEvent(
            provider="razorpay",
            event_id=event_id,
            event_type=event_type,
            payment_mode=mode,
            payload_hash=payload_hash,
            status="processed",
        )
        db.add(wh)
        db.flush()
    except IntegrityError:
        db.rollback()
        return {"status": "duplicate_ignored", "event_id": event_id}

    payment_entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
    order_id = payment_entity.get("order_id")
    payment_id = payment_entity.get("id")

    if event_type in {"payment.captured", "order.paid", "subscription.charged"} and order_id:
        tx = db.scalar(
            select(PaymentTransaction)
            .where(PaymentTransaction.razorpay_order_id == order_id)
            .with_for_update()
        )
        if tx and tx.status != "paid":
            user = db.get(User, tx.user_id)
            plan = db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.code == tx.plan_code))
            if user and plan:
                sub = activate_paid_subscription(db, user, plan, tx.payment_mode)
                tx.subscription_id = sub.id
                tx.razorpay_payment_id = payment_id or tx.razorpay_payment_id
                tx.status = "paid"

    db.commit()
    return {"status": "processed", "event_id": event_id, "event_type": event_type}
