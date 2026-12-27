from datetime import datetime
from decimal import Decimal
import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator


# --- Auth & User ---
class SignUpRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: UUID
    email: EmailStr
    full_name: str
    role: str
    retention_days: int
    created_at: datetime

    model_config = {"from_attributes": True}


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class RetentionUpdateRequest(BaseModel):
    retention_days: int = Field(ge=1, le=365)


# --- Validated Edit Plan Schema (NO shell commands allowed!) ---
class TimeRange(BaseModel):
    start_sec: float = Field(ge=0)
    end_sec: float = Field(gt=0)

    @model_validator(mode="after")
    def validate_order(self) -> "TimeRange":
        if self.end_sec <= self.start_sec:
            raise ValueError("end_sec must be greater than start_sec")
        return self


class TrimAction(BaseModel):
    enabled: bool = False
    start_sec: float = Field(default=0.0, ge=0)
    end_sec: float | None = Field(default=None, gt=0)
    cut_segments: list[TimeRange] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_bounds(self) -> "TrimAction":
        if self.end_sec is not None and self.end_sec <= self.start_sec:
            raise ValueError("trim.end_sec must be greater than trim.start_sec")
        return self


class RemovePausesAction(BaseModel):
    enabled: bool = False
    min_silence_sec: float = Field(default=0.8, ge=0.3, le=5.0)
    silence_threshold_db: float = Field(default=-32.0, ge=-60.0, le=-15.0)
    padding_sec: float = Field(default=0.12, ge=0.02, le=0.5)


class SubtitleSegment(BaseModel):
    start_sec: float = Field(ge=0)
    end_sec: float = Field(gt=0)
    text: str = Field(min_length=1, max_length=240)

    @model_validator(mode="after")
    def validate_segment(self) -> "SubtitleSegment":
        if self.end_sec <= self.start_sec:
            raise ValueError("Subtitle segment end_sec must exceed start_sec")
        return self


class SubtitlesAction(BaseModel):
    enabled: bool = False
    language: str = Field(default="en", min_length=2, max_length=16)
    font_size: int = Field(default=28, ge=14, le=72)
    position: Literal["bottom", "top", "center"] = "bottom"
    segments: list[SubtitleSegment] = Field(default_factory=list, max_length=1000)


class TextOverlayAction(BaseModel):
    kind: Literal["title", "overlay"] = "title"
    text: str = Field(min_length=1, max_length=120)
    start_sec: float = Field(default=0.0, ge=0)
    end_sec: float = Field(default=4.0, gt=0)
    position: Literal[
        "top",
        "center",
        "bottom",
        "top-left",
        "top-right",
        "bottom-left",
        "bottom-right",
    ] = "top"
    font_size: int = Field(default=40, ge=16, le=96)
    color: str = Field(default="#FFFFFF")

    @field_validator("color")
    @classmethod
    def validate_color(cls, v: str) -> str:
        if not re.match(r"^#[0-9A-Fa-f]{6}$", v):
            return "#FFFFFF"
        return v

    @model_validator(mode="after")
    def validate_times(self) -> "TextOverlayAction":
        if self.end_sec <= self.start_sec:
            raise ValueError("Overlay end_sec must exceed start_sec")
        return self


class LogoOverlayAction(BaseModel):
    enabled: bool = False
    position: Literal["top-left", "top-right", "bottom-left", "bottom-right"] = "top-right"
    scale: float = Field(default=0.14, ge=0.05, le=0.4)
    opacity: float = Field(default=0.9, ge=0.1, le=1.0)


class CropAction(BaseModel):
    aspect_ratio: Literal["original", "9:16", "16:9", "1:1"] = "original"
    focus: Literal["center", "top", "bottom", "left", "right"] = "center"


class AudioCleanupAction(BaseModel):
    volume_db: float = Field(default=0.0, ge=-20.0, le=20.0)
    noise_reduction: bool = False
    normalize_loudness: bool = False


class BackgroundMusicAction(BaseModel):
    enabled: bool = False
    music_volume: float = Field(default=0.22, ge=0.05, le=1.0)
    original_volume: float = Field(default=1.0, ge=0.2, le=2.0)
    ducking: bool = True


class TransitionsAction(BaseModel):
    enabled: bool = False
    transition_type: Literal["crossfade", "fade_black", "dissolve"] = "crossfade"
    duration_sec: float = Field(default=0.4, ge=0.2, le=1.5)


class UnsupportedRequest(BaseModel):
    request: str = Field(max_length=300)
    reason: str = Field(max_length=500)
    suggested_alternative: str = Field(max_length=500)


class RetainedClip(BaseModel):
    start_sec: float = Field(ge=0)
    end_sec: float = Field(gt=0)
    reason: str = Field(default="Key content", max_length=240)
    emphasis: bool = False

    @model_validator(mode="after")
    def validate_bounds(self) -> "RetainedClip":
        if self.end_sec <= self.start_sec:
            raise ValueError("retained_clip.end_sec must exceed start_sec")
        return self


class RemovedSection(BaseModel):
    start_sec: float = Field(ge=0)
    end_sec: float = Field(gt=0)
    reason: str = Field(default="Silence / filler", max_length=240)

    @model_validator(mode="after")
    def validate_bounds(self) -> "RemovedSection":
        if self.end_sec <= self.start_sec:
            raise ValueError("removed_section.end_sec must exceed start_sec")
        return self


class EmphasisMoment(BaseModel):
    start_sec: float = Field(ge=0)
    end_sec: float = Field(gt=0)
    label: str = Field(min_length=1, max_length=120)
    effect: Literal["zoom_in", "title_callout", "highlight_caption"] = "zoom_in"

    @model_validator(mode="after")
    def validate_bounds(self) -> "EmphasisMoment":
        if self.end_sec <= self.start_sec:
            raise ValueError("emphasis_moment.end_sec must exceed start_sec")
        return self


class ReframeKeyframe(BaseModel):
    time_sec: float = Field(ge=0)
    focus_x_norm: float = Field(default=0.5, ge=0.0, le=1.0)
    focus_y_norm: float = Field(default=0.45, ge=0.0, le=1.0)


class SmartReframeConfig(BaseModel):
    enabled: bool = False
    target_aspect_ratio: Literal["original", "9:16", "16:9", "1:1"] = "9:16"
    default_focus_x_norm: float = Field(default=0.5, ge=0.0, le=1.0)
    default_focus_y_norm: float = Field(default=0.45, ge=0.0, le=1.0)
    keyframes: list[ReframeKeyframe] = Field(default_factory=list, max_length=120)


class EditPlan(BaseModel):
    summary: str = Field(default="Structured video editing plan", max_length=600)
    preset_id: str | None = Field(default=None, max_length=64)
    editing_style: Literal["talking_head", "fast_paced", "cinematic", "highlight_reel", "minimal"] = "talking_head"
    recommended_duration_sec: float | None = Field(default=None, ge=0)
    retained_clips: list[RetainedClip] = Field(default_factory=list, max_length=100)
    removed_sections: list[RemovedSection] = Field(default_factory=list, max_length=100)
    emphasis_moments: list[EmphasisMoment] = Field(default_factory=list, max_length=30)
    smart_reframe: SmartReframeConfig = Field(default_factory=SmartReframeConfig)
    trim: TrimAction = Field(default_factory=TrimAction)
    remove_pauses: RemovePausesAction = Field(default_factory=RemovePausesAction)
    subtitles: SubtitlesAction = Field(default_factory=SubtitlesAction)
    text_overlays: list[TextOverlayAction] = Field(default_factory=list, max_length=10)
    logo_overlay: LogoOverlayAction = Field(default_factory=LogoOverlayAction)
    crop: CropAction = Field(default_factory=CropAction)
    audio_cleanup: AudioCleanupAction = Field(default_factory=AudioCleanupAction)
    background_music: BackgroundMusicAction = Field(default_factory=BackgroundMusicAction)
    transitions: TransitionsAction = Field(default_factory=TransitionsAction)
    unsupported_requests: list[UnsupportedRequest] = Field(default_factory=list, max_length=10)
    estimated_output_duration_sec: float | None = Field(default=None, ge=0)


# --- Video Intelligence Schemas ---
class SceneSegment(BaseModel):
    scene_index: int
    start_sec: float
    end_sec: float
    duration_sec: float


class FillerWordHit(BaseModel):
    word: str
    start_sec: float
    end_sec: float
    context: str = ""


class ImportantMoment(BaseModel):
    start_sec: float
    end_sec: float
    score: float
    reason: str


class FaceDetectionTrack(BaseModel):
    faces_detected_frames: int = 0
    sampled_frames: int = 0
    primary_focus_x_norm: float = 0.5
    primary_focus_y_norm: float = 0.45
    keyframes: list[ReframeKeyframe] = Field(default_factory=list)


class VideoIntelligenceReport(BaseModel):
    metadata: dict = Field(default_factory=dict)
    scenes: list[SceneSegment] = Field(default_factory=list)
    transcript: list[SubtitleSegment] = Field(default_factory=list)
    transcription_provider: str = "local"
    transcription_warning: str | None = None
    silences: list[TimeRange] = Field(default_factory=list)
    filler_words: list[FillerWordHit] = Field(default_factory=list)
    important_moments: list[ImportantMoment] = Field(default_factory=list)
    face_tracking: FaceDetectionTrack = Field(default_factory=FaceDetectionTrack)
    warnings: list[str] = Field(default_factory=list)


class AnalysisJobOut(BaseModel):
    id: UUID
    project_id: UUID
    status: str
    progress_pct: int
    current_step: str
    result_json: dict | None = None
    error_message: str | None = None
    retry_count: int
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None


class EditingPresetOut(BaseModel):
    id: str
    name: str
    description: str
    editing_style: str
    aspect_ratio: str
    prompt_template: str


# --- Projects & Uploads ---
class UploadInitRequest(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    filename: str = Field(min_length=1, max_length=255)
    mime_type: str
    size_bytes: int = Field(gt=0)
    prompt: str = Field(default="", max_length=3000)
    preset_id: str | None = Field(default=None, max_length=64)


class UploadInitResponse(BaseModel):
    project_id: UUID
    upload_url: str
    s3_key: str
    method: str = "PUT"


class GeneratePlanRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=3000)
    preset_id: str | None = Field(default=None, max_length=64)


class UpdatePlanRequest(BaseModel):
    edit_plan: EditPlan


class ProjectOut(BaseModel):
    id: UUID
    title: str
    prompt: str
    preset_id: str | None = None
    status: str
    analysis_status: str = "pending"
    analysis_json: dict | None = None
    source_filename: str | None
    source_mime_type: str | None
    source_size_bytes: int | None
    source_duration_seconds: float | None
    source_width: int | None
    source_height: int | None
    source_fps: float | None
    has_logo: bool = False
    has_music: bool = False
    edit_plan_json: dict | None
    plan_version: int
    estimated_charge_minutes: Decimal = Decimal("0.00")
    source_preview_url: str | None = None
    expires_at: datetime | None
    created_at: datetime
    updated_at: datetime


# --- Render Jobs ---
class ApproveRenderRequest(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=128)
    confirm_revision_charge: bool = True


class RenderJobOut(BaseModel):
    id: UUID
    project_id: UUID
    plan_version: int
    status: str
    progress_pct: int
    current_step: str
    minutes_charged: Decimal
    charge_status: str
    watermarked: bool
    output_size_bytes: int | None
    output_duration_seconds: float | None
    estimated_cost_inr: Decimal
    worker_logs: str
    error_message: str | None
    retry_count: int
    approved_plan_json: dict
    source_preview_url: str | None = None
    output_preview_url: str | None = None
    download_url: str | None = None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


# --- Billing & Subscriptions ---
class SubscriptionPlanOut(BaseModel):
    id: UUID
    code: str
    name: str
    description: str
    price_inr: int
    monthly_minutes: Decimal
    max_video_seconds: int
    max_renders_per_period: int | None
    watermark_enabled: bool
    is_active: bool
    sort_order: int = 0

    model_config = {"from_attributes": True}


class PlanUpdateAdminRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = None
    price_inr: int | None = Field(default=None, ge=0, le=100000)
    monthly_minutes: Decimal | None = Field(default=None, gt=0, le=10000)
    max_video_seconds: int | None = Field(default=None, ge=30, le=3600)
    watermark_enabled: bool | None = None
    is_active: bool | None = None


class UserSubscriptionOut(BaseModel):
    id: UUID
    plan_code: str
    plan_name: str
    plan_price_inr: int = 0
    plan_sort_order: int = 0
    status: str
    payment_mode: str
    current_period_start: datetime
    current_period_end: datetime
    cancel_at_period_end: bool
    minutes_allowance: Decimal
    minutes_used: Decimal
    minutes_reserved: Decimal
    minutes_remaining: Decimal
    renders_completed: int
    max_video_seconds: int
    watermark_enabled: bool
    export_resolution: str = "1080p MP4"


class CheckoutCreateRequest(BaseModel):
    plan_code: str
    payment_mode: Literal["test", "live"] | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)


class CheckoutCreateResponse(BaseModel):
    transaction_id: UUID
    plan_code: str
    plan_name: str
    amount_inr: int
    currency: str
    payment_mode: str
    provider: str
    razorpay_key_id: str | None = None
    razorpay_order_id: str | None = None
    razorpay_subscription_id: str | None = None
    test_simulation_available: bool = False


class CheckoutVerifyRequest(BaseModel):
    transaction_id: UUID
    razorpay_payment_id: str | None = None
    razorpay_order_id: str | None = None
    razorpay_subscription_id: str | None = None
    razorpay_signature: str | None = None
    simulate_test_payment: bool = False


class PaymentTransactionOut(BaseModel):
    id: UUID
    plan_code: str
    amount_inr: int
    currency: str
    payment_mode: str
    provider: str
    razorpay_order_id: str | None
    razorpay_payment_id: str | None
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}
