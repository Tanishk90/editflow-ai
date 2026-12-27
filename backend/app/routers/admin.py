from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import PaymentTransaction, Project, RenderJob, SubscriptionPlan, User, UserSubscription
from app.schemas import PlanUpdateAdminRequest, SubscriptionPlanOut
from app.security import require_admin
from app.services.billing import seed_subscription_plans
from app.services.retention import purge_expired_projects


router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/overview")
def admin_overview(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    seed_subscription_plans(db)
    total_users = db.scalar(select(func.count(User.id))) or 0
    total_projects = db.scalar(select(func.count(Project.id)).where(Project.deleted_at.is_(None))) or 0
    total_jobs = db.scalar(select(func.count(RenderJob.id))) or 0
    failed_jobs_count = db.scalar(select(func.count(RenderJob.id)).where(RenderJob.status == "failed")) or 0
    completed_jobs_count = db.scalar(select(func.count(RenderJob.id)).where(RenderJob.status == "completed")) or 0
    total_minutes_charged = db.scalar(
        select(func.coalesce(func.sum(RenderJob.minutes_charged), 0)).where(RenderJob.charge_status == "charged")
    ) or Decimal("0.00")
    total_est_cost = db.scalar(
        select(func.coalesce(func.sum(RenderJob.estimated_cost_inr), 0)).where(RenderJob.status == "completed")
    ) or Decimal("0.00")

    test_revenue = db.scalar(
        select(func.coalesce(func.sum(PaymentTransaction.amount_inr), 0)).where(
            PaymentTransaction.status == "paid",
            PaymentTransaction.payment_mode == "test",
        )
    ) or 0
    live_revenue = db.scalar(
        select(func.coalesce(func.sum(PaymentTransaction.amount_inr), 0)).where(
            PaymentTransaction.status == "paid",
            PaymentTransaction.payment_mode == "live",
        )
    ) or 0

    users = db.scalars(select(User).order_by(User.created_at.desc()).limit(50)).all()
    user_rows = []
    for u in users:
        sub = db.scalar(
            select(UserSubscription)
            .where(UserSubscription.user_id == u.id, UserSubscription.status == "active")
            .order_by(UserSubscription.created_at.desc())
        )
        plan = db.get(SubscriptionPlan, sub.plan_id) if sub else None
        user_rows.append(
            {
                "id": str(u.id),
                "email": u.email,
                "full_name": u.full_name,
                "role": u.role,
                "plan_name": plan.name if plan else "None",
                "minutes_used": float(sub.minutes_used) if sub else 0.0,
                "minutes_allowance": float(sub.minutes_allowance) if sub else 0.0,
                "created_at": u.created_at,
            }
        )

    jobs = db.scalars(select(RenderJob).order_by(RenderJob.created_at.desc()).limit(50)).all()
    job_rows = [
        {
            "id": str(j.id),
            "project_id": str(j.project_id),
            "user_id": str(j.user_id),
            "status": j.status,
            "charge_status": j.charge_status,
            "minutes_charged": float(j.minutes_charged),
            "estimated_cost_inr": float(j.estimated_cost_inr),
            "error_message": j.error_message,
            "retry_count": j.retry_count,
            "created_at": j.created_at,
        }
        for j in jobs
    ]

    plans = db.scalars(select(SubscriptionPlan).order_by(SubscriptionPlan.sort_order.asc())).all()
    return {
        "metrics": {
            "total_users": total_users,
            "total_projects": total_projects,
            "total_jobs": total_jobs,
            "completed_jobs": completed_jobs_count,
            "failed_jobs": failed_jobs_count,
            "total_minutes_charged": float(total_minutes_charged),
            "estimated_processing_cost_inr": float(total_est_cost),
            "test_revenue_inr": int(test_revenue),
            "live_revenue_inr": int(live_revenue),
        },
        "users": user_rows,
        "jobs": job_rows,
        "plans": [SubscriptionPlanOut.model_validate(p) for p in plans],
    }


@router.patch("/plans/{plan_code}", response_model=SubscriptionPlanOut)
def update_plan(
    plan_code: str,
    payload: PlanUpdateAdminRequest,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    plan = db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.code == plan_code))
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(plan, field, value)
    db.commit()
    db.refresh(plan)
    return SubscriptionPlanOut.model_validate(plan)


@router.post("/retention/run")
def run_retention_cleanup(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    deleted_count = purge_expired_projects(db)
    return {"ok": True, "purged_projects": deleted_count}
