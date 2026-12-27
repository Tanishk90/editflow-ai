import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import MinuteLedger, PaymentTransaction, SubscriptionPlan, User, UserSubscription
from app.schemas import (
    CheckoutCreateRequest,
    CheckoutCreateResponse,
    CheckoutVerifyRequest,
    PaymentTransactionOut,
    SubscriptionPlanOut,
)
from app.security import get_current_user
from app.services.billing import (
    create_checkout,
    downgrade_to_free_plan,
    ensure_user_subscription,
    generate_invoice_pdf_bytes,
    get_subscription_summary,
    handle_razorpay_webhook,
    seed_subscription_plans,
    verify_checkout_and_activate,
)


router = APIRouter(prefix="/api/billing", tags=["billing"])


@router.get("/plans")
def list_plans(db: Session = Depends(get_db)):
    seed_subscription_plans(db)
    plans = db.scalars(
        select(SubscriptionPlan)
        .where(SubscriptionPlan.is_active == True)  # noqa: E712
        .order_by(SubscriptionPlan.sort_order.asc())
    ).all()
    return {"plans": [SubscriptionPlanOut.model_validate(p) for p in plans]}


@router.get("/me")
def billing_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sub_summary = get_subscription_summary(db, user)
    transactions = db.scalars(
        select(PaymentTransaction)
        .where(PaymentTransaction.user_id == user.id)
        .order_by(PaymentTransaction.created_at.desc())
    ).all()
    subscriptions = db.scalars(
        select(UserSubscription)
        .where(UserSubscription.user_id == user.id)
        .order_by(UserSubscription.created_at.desc())
        .limit(20)
    ).all()
    plan_map = {
        p.id: p for p in db.scalars(select(SubscriptionPlan)).all()
    }
    ledger = db.scalars(
        select(MinuteLedger)
        .where(MinuteLedger.user_id == user.id)
        .order_by(MinuteLedger.created_at.desc())
        .limit(30)
    ).all()
    return {
        "subscription": sub_summary,
        "subscription_history": [
            {
                "id": str(s.id),
                "plan_code": plan_map[s.plan_id].code if s.plan_id in plan_map else "unknown",
                "plan_name": plan_map[s.plan_id].name if s.plan_id in plan_map else "Unknown",
                "status": s.status,
                "payment_mode": s.payment_mode,
                "cancel_at_period_end": s.cancel_at_period_end,
                "minutes_used": float(s.minutes_used),
                "minutes_allowance": float(s.minutes_allowance),
                "current_period_start": s.current_period_start,
                "current_period_end": s.current_period_end,
                "created_at": s.created_at,
            }
            for s in subscriptions
        ],
        "transactions": [PaymentTransactionOut.model_validate(t) for t in transactions],
        "ledger": [
            {
                "id": str(item.id),
                "action": item.action,
                "minutes_delta": float(item.minutes_delta),
                "note": item.note,
                "render_job_id": str(item.render_job_id),
                "created_at": item.created_at,
            }
            for item in ledger
        ],
    }


@router.get("/transactions/{transaction_id}/invoice")
def download_invoice(
    transaction_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tx = db.scalar(
        select(PaymentTransaction).where(
            PaymentTransaction.id == transaction_id,
            PaymentTransaction.user_id == user.id,
        )
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")
    if tx.status != "paid":
        raise HTTPException(status_code=400, detail="Invoice is only available for paid transactions")

    plan = db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.code == tx.plan_code))
    plan_name = plan.name if plan else tx.plan_code.title()
    pdf_bytes = generate_invoice_pdf_bytes(tx, user, plan_name)
    filename = f"EditFlow_Invoice_{str(tx.id)[:8].upper()}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/checkout", response_model=CheckoutCreateResponse)
def checkout_create(
    payload: CheckoutCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return create_checkout(db, user, payload.plan_code, payload.payment_mode, payload.idempotency_key)


@router.post("/verify")
def checkout_verify(
    payload: CheckoutVerifyRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_checkout_and_activate(
        db,
        user=user,
        transaction_id=payload.transaction_id,
        razorpay_payment_id=payload.razorpay_payment_id,
        razorpay_order_id=payload.razorpay_order_id,
        razorpay_signature=payload.razorpay_signature,
        simulate_test_payment=payload.simulate_test_payment,
    )
    return {"ok": True, "subscription": get_subscription_summary(db, user)}


@router.post("/cancel")
def cancel_subscription(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sub = ensure_user_subscription(db, user)
    plan = db.get(SubscriptionPlan, sub.plan_id)
    if plan.code == "free_trial":
        raise HTTPException(status_code=400, detail="Free Trial has no recurring paid subscription to cancel")
    sub.cancel_at_period_end = True
    db.commit()
    return {"ok": True, "subscription": get_subscription_summary(db, user)}


@router.post("/renew")
def renew_subscription(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sub = ensure_user_subscription(db, user)
    plan = db.get(SubscriptionPlan, sub.plan_id)
    if plan.code == "free_trial":
        raise HTTPException(status_code=400, detail="Upgrade to a paid plan to renew monthly minutes")
    if sub.cancel_at_period_end:
        sub.cancel_at_period_end = False
        db.commit()
        return {"ok": True, "resumed": True, "subscription": get_subscription_summary(db, user)}
    checkout = create_checkout(db, user, plan.code, sub.payment_mode)
    return {"ok": True, "resumed": False, "checkout": checkout}


@router.post("/downgrade-free")
def downgrade_free(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    downgrade_to_free_plan(db, user)
    return {"ok": True, "subscription": get_subscription_summary(db, user)}


@router.post("/webhooks/razorpay")
async def razorpay_webhook(
    request: Request,
    x_razorpay_signature: str | None = Header(default=None),
    x_razorpay_event_id: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    raw_body = await request.body()
    payload = await request.json()
    return handle_razorpay_webhook(
        db=db,
        raw_body=raw_body,
        signature=x_razorpay_signature,
        payload=payload,
        header_event_id=x_razorpay_event_id,
    )
