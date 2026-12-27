from contextlib import asynccontextmanager
import logging
import threading
import time

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import OperationalError

from app.config import settings
from app.database import SessionLocal
from app.routers import admin, auth, billing, projects, renders, storage_mock
from app.services.billing import seed_subscription_plans
from app.worker import resolve_queue_backend


logger = logging.getLogger("editflow.main")


def _seed_plans_with_retry(attempts: int = 3) -> None:
    """Retry initial DB seeding briefly so Neon free-tier cold-start wakeups succeed."""
    for idx in range(attempts):
        try:
            with SessionLocal() as db:
                seed_subscription_plans(db)
            return
        except OperationalError as exc:
            if idx == attempts - 1:
                logger.warning("Could not seed plans during startup (DB waking up?): %s", exc)
                return
            time.sleep(1.5 * (idx + 1))


@asynccontextmanager
async def lifespan(_: FastAPI):
    _seed_plans_with_retry()
    stop_event: threading.Event | None = None
    worker_thread: threading.Thread | None = None
    if settings.RUN_EMBEDDED_WORKER:
        from app.worker import run_worker_loop

        stop_event = threading.Event()
        worker_thread = threading.Thread(
            target=run_worker_loop,
            args=(stop_event,),
            daemon=True,
            name="editflow-embedded-worker",
        )
        worker_thread.start()
    try:
        yield
    finally:
        if stop_event:
            stop_event.set()
        if worker_thread and worker_thread.is_alive():
            worker_thread.join(timeout=3)


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL, "http://localhost:3000", "http://127.0.0.1:3000"],
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(projects.router)
app.include_router(renders.router)
app.include_router(billing.router)
app.include_router(admin.router)
app.include_router(storage_mock.router)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "s3_mode": settings.S3_MODE,
        "razorpay_mode": settings.RAZORPAY_MODE,
        "embedded_worker": settings.RUN_EMBEDDED_WORKER,
        "queue_backend": resolve_queue_backend(),
        "low_memory_mode": settings.LOW_MEMORY_MODE,
    }
