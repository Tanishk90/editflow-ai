from dataclasses import dataclass
import json
from pathlib import Path
import subprocess

from PIL import Image

from app.config import settings


ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm"}
ALLOWED_VIDEO_MIMES = {
    "video/mp4",
    "video/quicktime",
    "video/webm",
    "application/octet-stream",
}
ALLOWED_FFPROBE_FORMATS = {"mp4", "mov", "webm", "matroska"}


@dataclass
class MediaMetadata:
    duration_seconds: float
    width: int
    height: int
    fps: float
    has_audio: bool
    format_name: str
    size_bytes: int


def _parse_fps(rate_str: str | None) -> float:
    if not rate_str or "/" not in rate_str:
        return 30.0
    try:
        num_s, den_s = rate_str.split("/", 1)
        num, den = float(num_s), float(den_s)
        if den <= 0:
            return 30.0
        val = num / den
        return round(val, 2) if 1 <= val <= 240 else 30.0
    except Exception:
        return 30.0


def probe_video_file(file_path: Path, max_duration_seconds: int, max_size_bytes: int) -> MediaMetadata:
    if not file_path.is_file():
        raise ValueError("Uploaded video file was not found")

    size_bytes = file_path.stat().st_size
    if size_bytes <= 0:
        raise ValueError("Uploaded video file is empty")
    if size_bytes > max_size_bytes:
        max_mb = round(max_size_bytes / (1024 * 1024))
        raise ValueError(f"Video file exceeds maximum allowed size of {max_mb} MB")

    cmd = [
        settings.FFPROBE_BIN,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if proc.returncode != 0:
        raise ValueError("Uploaded file is not a valid or readable video container")

    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError("Failed to inspect video metadata") from exc

    fmt = data.get("format", {})
    format_name = str(fmt.get("format_name", "")).lower()
    format_tokens = {tok.strip() for tok in format_name.split(",") if tok.strip()}
    if not (format_tokens & ALLOWED_FFPROBE_FORMATS):
        raise ValueError(f"Unsupported video container '{format_name}'. Allowed formats: MP4, MOV, WebM.")

    streams = data.get("streams", [])
    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    if not video_streams:
        raise ValueError("Uploaded file does not contain a valid video track")

    v = video_streams[0]
    width = int(v.get("width") or 0)
    height = int(v.get("height") or 0)
    if width <= 0 or height <= 0:
        raise ValueError("Invalid video dimensions detected")

    duration = float(fmt.get("duration") or v.get("duration") or 0.0)
    if duration <= 0.1:
        raise ValueError("Video duration could not be determined or is too short")
    if duration > max_duration_seconds:
        max_mins = round(max_duration_seconds / 60, 1)
        actual_mins = round(duration / 60, 2)
        raise ValueError(
            f"Video is {actual_mins} minutes long, exceeding your plan limit of {max_mins} minutes ({max_duration_seconds}s)."
        )

    fps = _parse_fps(v.get("avg_frame_rate") or v.get("r_frame_rate"))
    return MediaMetadata(
        duration_seconds=round(duration, 2),
        width=width,
        height=height,
        fps=fps,
        has_audio=bool(audio_streams),
        format_name=format_name,
        size_bytes=size_bytes,
    )


def validate_image_asset(file_path: Path, max_bytes: int = 10 * 1024 * 1024) -> None:
    if file_path.stat().st_size > max_bytes:
        raise ValueError("Logo image exceeds 10 MB limit")
    try:
        with Image.open(file_path) as img:
            img.verify()
            if img.format not in {"PNG", "JPEG", "WEBP"}:
                raise ValueError("Logo must be PNG, JPEG, or WebP")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Invalid image file for logo") from exc


def validate_audio_asset(file_path: Path, max_bytes: int = 50 * 1024 * 1024) -> float:
    if file_path.stat().st_size > max_bytes:
        raise ValueError("Background music file exceeds 50 MB limit")
    cmd = [
        settings.FFPROBE_BIN,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    if proc.returncode != 0:
        raise ValueError("Uploaded background music is not a valid audio file")
    data = json.loads(proc.stdout)
    audio_streams = [s for s in data.get("streams", []) if s.get("codec_type") == "audio"]
    if not audio_streams:
        raise ValueError("No audio stream found in uploaded music file")
    return float(data.get("format", {}).get("duration") or 0.0)
