from pathlib import Path
import subprocess

import httpx

from app.config import settings
from app.schemas import SubtitleSegment
from app.services.stt import detect_non_silent_intervals


_FASTER_WHISPER_CACHE: dict[str, object] = {}


def _extract_audio_wav(video_path: Path, wav_path: Path) -> bool:
    cmd = [
        settings.FFMPEG_BIN,
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(wav_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    return proc.returncode == 0 and wav_path.is_file() and wav_path.stat().st_size > 1000


def _transcribe_with_openai(wav_path: Path, duration_sec: float, language: str) -> list[SubtitleSegment]:
    with wav_path.open("rb") as audio_file:
        resp = httpx.post(
            "https://api.openai.com/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"},
            data={
                "model": settings.WHISPER_MODEL,
                "language": language[:2],
                "response_format": "verbose_json",
            },
            files={"file": ("audio.wav", audio_file, "audio/wav")},
            timeout=180.0,
        )
    resp.raise_for_status()
    payload = resp.json()
    segments: list[SubtitleSegment] = []
    for seg in payload.get("segments", []):
        text = str(seg.get("text", "")).strip()
        start = max(0.0, float(seg.get("start", 0.0)))
        end = min(duration_sec, float(seg.get("end", start + 1.0)))
        if text and end > start:
            segments.append(
                SubtitleSegment(start_sec=round(start, 2), end_sec=round(end, 2), text=text[:240])
            )
    return segments


def _transcribe_with_faster_whisper(wav_path: Path, duration_sec: float, language: str) -> list[SubtitleSegment]:
    from faster_whisper import WhisperModel

    model_name = settings.FASTER_WHISPER_MODEL
    if model_name not in _FASTER_WHISPER_CACHE:
        _FASTER_WHISPER_CACHE[model_name] = WhisperModel(model_name, device="cpu", compute_type="int8")
    model: WhisperModel = _FASTER_WHISPER_CACHE[model_name]  # type: ignore[assignment]
    raw_segments, _ = model.transcribe(str(wav_path), language=language[:2], vad_filter=True)
    segments: list[SubtitleSegment] = []
    for seg in raw_segments:
        text = seg.text.strip()
        start = max(0.0, float(seg.start))
        end = min(duration_sec, float(seg.end))
        if text and end > start:
            segments.append(
                SubtitleSegment(start_sec=round(start, 2), end_sec=round(end, 2), text=text[:240])
            )
    return segments


def transcribe_video_with_timestamps(
    video_path: Path,
    work_dir: Path,
    duration_sec: float,
    has_audio: bool,
    language: str = "en",
) -> tuple[list[SubtitleSegment], str, str | None]:
    """
    Transcribe speech with timestamps.
    Returns (segments, provider_used, warning_message).
    """
    if not has_audio:
        return [], "none", "Source video has no audio stream; speech transcription was skipped."

    work_dir.mkdir(parents=True, exist_ok=True)
    wav_path = work_dir / "intel_audio.wav"
    if not _extract_audio_wav(video_path, wav_path):
        return [], "none", "Could not extract audio track for transcription."

    provider = settings.STT_PROVIDER.lower()
    if provider == "auto":
        provider = "openai" if settings.OPENAI_API_KEY else "local"

    warning: str | None = None
    if provider == "openai":
        if not settings.OPENAI_API_KEY:
            warning = "OPENAI_API_KEY is not configured; falling back to local speech-activity captions."
        else:
            try:
                segs = _transcribe_with_openai(wav_path, duration_sec, language)
                return segs, "openai_whisper", None
            except Exception as exc:
                warning = f"OpenAI Whisper transcription failed ({exc}); used local speech-activity fallback."

    if provider == "faster_whisper":
        if not settings.ALLOW_LOCAL_WHISPER:
            warning = "Local Whisper model loading is disabled in low-memory mode; used speech-activity fallback."
        else:
            try:
                segs = _transcribe_with_faster_whisper(wav_path, duration_sec, language)
                return segs, "faster_whisper", None
            except Exception as exc:
                warning = f"Local Whisper transcription unavailable ({exc}); used speech-activity fallback."

    # Deterministic local speech-activity fallback (offline, zero API cost)
    intervals = detect_non_silent_intervals(
        wav_path, duration_sec, min_silence_sec=0.5, silence_threshold_db=-35.0
    )
    segments: list[SubtitleSegment] = []
    for s, e in intervals[:100]:
        if e - s < 0.35:
            continue
        cur = s
        while cur < e - 0.25:
            nxt = min(e, cur + 4.0)
            segments.append(
                SubtitleSegment(
                    start_sec=round(cur, 2),
                    end_sec=round(nxt, 2),
                    text=f"[{language.upper()}] Spoken segment {len(segments) + 1} ({cur:.1f}s - {nxt:.1f}s)",
                )
            )
            cur = nxt
    return segments, "local_vad", warning
