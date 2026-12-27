from pathlib import Path
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=[str(BASE_DIR / ".env"), str(BASE_DIR / "backend" / ".env")],
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "EditFlow AI"
    APP_ENV: str = "development"
    SECRET_KEY: str = "dev-editflow-secret-key-change-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7
    FRONTEND_URL: str = "http://localhost:3000"
    BACKEND_URL: str = "http://localhost:8000"
    ADMIN_EMAIL: str = "admin@editflow.ai"

    # Database
    DATABASE_URL: str = "postgresql+psycopg://editflow:editflow@localhost:5433/editflow"

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        if isinstance(value, str):
            if value.startswith("postgres://"):
                return "postgresql+psycopg://" + value[len("postgres://"):]
            if value.startswith("postgresql://"):
                return "postgresql+psycopg://" + value[len("postgresql://"):]
        return value

    # Queue & Worker (auto, redis, postgres)
    QUEUE_BACKEND: str = "auto"
    REDIS_URL: str = "redis://localhost:6379/0"
    POSTGRES_POLL_INTERVAL_SECONDS: float = 2.0
    RUN_EMBEDDED_WORKER: bool = False
    WORKER_CONCURRENCY: int = 1
    MAX_CONCURRENT_JOBS_PER_USER: int = 1

    # FFmpeg & Low-Memory Free-Tier Controls
    LOW_MEMORY_MODE: bool = False
    FFMPEG_BIN: str = "ffmpeg"
    FFPROBE_BIN: str = "ffprobe"
    FFMPEG_THREADS: int = 1
    FFMPEG_PRESET: str = "veryfast"
    MAX_OUTPUT_HEIGHT: int = 720

    # Storage (local signed S3-compatible or real S3/R2/MinIO)
    S3_MODE: str = "local"
    LOCAL_STORAGE_DIR: str = str(BASE_DIR / "local_s3_storage")
    S3_ENDPOINT_URL: str = ""
    S3_REGION: str = "ap-south-1"
    S3_BUCKET: str = "editflow-private-media"
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    PRESIGNED_URL_TTL_SECONDS: int = 900

    # AI Planner (auto, openai, anthropic, gemini, local)
    AI_PROVIDER: str = "auto"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-3-5-sonnet-latest"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"

    # Speech-to-Text (auto, openai, faster_whisper, local)
    STT_PROVIDER: str = "auto"
    ALLOW_LOCAL_WHISPER: bool = False
    WHISPER_MODEL: str = "whisper-1"
    FASTER_WHISPER_MODEL: str = "tiny"
    ANALYSIS_FACE_SAMPLE_FPS: float = 1.0

    # Razorpay
    RAZORPAY_MODE: str = "test"
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""

    # Privacy, limits, and cost estimation
    DEFAULT_RETENTION_DAYS: int = 30
    MAX_VIDEO_DURATION_SECONDS: int = 1200
    FREE_TRIAL_MAX_DURATION_SECONDS: int = 120
    MAX_UPLOAD_SIZE_MB: int = 2048
    ESTIMATED_COST_PER_RENDER_MINUTE_INR: float = 2.50


settings = Settings()
