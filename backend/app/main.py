from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import SessionLocal
from app.routers import admin, auth, billing, projects, renders, storage_mock
from app.services.billing import seed_subscription_plans


@asynccontextmanager
async def lifespan(_: FastAPI):
    with SessionLocal() as db:
        seed_subscription_plans(db)
    yield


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
    }
