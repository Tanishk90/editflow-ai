from pathlib import Path
import re
import subprocess

import httpx

from app.config import settings
from app.schemas import SubtitleSegment


def _resolve_stt_provider() -> str:
    provider = settings.STT_PROVIDER.lower()
    if provider != "auto":
        return provider
    if settings.OPENAI_API_KEY:
        return "openai"
    return "local"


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
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return proc.returncode == 0 and wav_path.is_file() and wav_path.stat().st_size > 1000


def detect_non_silent_intervals(
    media_path: Path,
    total_duration: float,
    min_silence_sec: float = 0.8,
    silence_threshold_db: float = -32.0,
    padding_sec: float = 0.12,
) -> list[tuple[float, float]]:
    cmd = [
        settings.FFMPEG_BIN,
        "-i",
        str(media_path),
        "-af",
        f"silencedetect=noise={silence_threshold_db}dB:d={min_silence_sec}",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    stderr = proc.stderr or ""

    silences: list[tuple[float, float]] = []
    current_start: float | None = None
    for line in stderr.splitlines():
        m_start = re.search(r"silence_start:\s*([0-9.]+)", line)
        if m_start:
            current_start = float(m_start.group(1))
        m_end = re.search(r"silence_end:\s*([0-9.]+)", line)
        if m_end and current_start is not None:
            silences.append((current_start, float(m_end.group(1))))
            current_start = None
    if current_start is not None:
        silences.append((current_start, total_duration))

    if not silences:
        return [(0.0, total_duration)]

    keep: list[tuple[float, float]] = []
    cursor = 0.0
    for s_start, s_end in silences:
        seg_start = max(0.0, cursor - (padding_sec if cursor > 0 else 0.0))
        seg_end = min(total_duration, s_start + padding_sec)
        if seg_end - seg_start >= 0.25:
            keep.append((round(seg_start, 3), round(seg_end, 3)))
        cursor = max(cursor, s_end)

    if total_duration - cursor >= 0.25:
        seg_start = max(0.0, cursor - padding_sec)
        keep.append((round(seg_start, 3), round(total_duration, 3)))

    return keep or [(0.0, total_duration)]


def generate_subtitles_for_video(
    video_path: Path,
    work_dir: Path,
    duration_sec: float,
    language: str = "en",
) -> list[SubtitleSegment]:
    provider = _resolve_stt_provider()
    wav_path = work_dir / "stt_audio.wav"
    has_audio = _extract_audio_wav(video_path, wav_path)

    if provider == "openai" and settings.OPENAI_API_KEY and has_audio:
        try:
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
            segments = []
            for seg in payload.get("segments", []):
                text = str(seg.get("text", "")).strip()
                start = max(0.0, float(seg.get("start", 0.0)))
                end = min(duration_sec, float(seg.get("end", start + 1.0)))
                if text and end > start:
                    segments.append(SubtitleSegment(start_sec=round(start, 2), end_sec=round(end, 2), text=text[:240]))
            if segments:
                return segments
        except Exception:
            pass

    # Local speech-activity / deterministic caption generator when no external STT key is set
    if has_audio:
        intervals = detect_non_silent_intervals(wav_path, duration_sec, min_silence_sec=0.5, silence_threshold_db=-35.0)
    else:
        intervals = [(0.0, min(duration_sec, 4.0))]

    segments: list[SubtitleSegment] = []
    for idx, (s, e) in enumerate(intervals[:50], start=1):
        if e - s < 0.4:
            continue
        # Chunk long speech spans into ~4-second subtitle cues
        cur = s
        while cur < e - 0.3:
            nxt = min(e, cur + 4.0)
            segments.append(
                SubtitleSegment(
                    start_sec=round(cur, 2),
                    end_sec=round(nxt, 2),
                    text=f"[{language.upper()}] Spoken segment {len(segments) + 1} ({cur:.1f}s - {nxt:.1f}s)",
                )
            )
            cur = nxt

    if not segments:
        segments.append(
            SubtitleSegment(
                start_sec=0.0,
                end_sec=round(min(duration_sec, 3.0), 2),
                text=f"[{language.upper()}] EditFlow AI Captions",
            )
        )
    return segments
