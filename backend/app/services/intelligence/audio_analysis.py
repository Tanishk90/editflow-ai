from pathlib import Path
import re
import subprocess

from app.config import settings
from app.schemas import FillerWordHit, SubtitleSegment, TimeRange


FILLER_PATTERNS = [
    r"\bum+\b",
    r"\buh+\b",
    r"\berm+\b",
    r"\bah+\b",
    r"\byou know\b",
    r"\bi mean\b",
    r"\bbasically\b",
    r"\bactually\b",
    r"\bliterally\b",
    r"\bsort of\b",
    r"\bkind of\b",
]
FILLER_REGEX = re.compile("|".join(FILLER_PATTERNS), re.IGNORECASE)


def detect_silences(
    media_path: Path,
    total_duration: float,
    has_audio: bool,
    min_silence_sec: float = 0.7,
    silence_threshold_db: float = -32.0,
) -> list[TimeRange]:
    """Detect silence ranges in seconds using FFmpeg silencedetect."""
    if not has_audio or total_duration <= 0.2:
        return []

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

    silences: list[TimeRange] = []
    current_start: float | None = None
    for line in stderr.splitlines():
        m_start = re.search(r"silence_start:\s*([0-9.]+)", line)
        if m_start:
            current_start = float(m_start.group(1))
        m_end = re.search(r"silence_end:\s*([0-9.]+)", line)
        if m_end and current_start is not None:
            s = round(max(0.0, current_start), 2)
            e = round(min(total_duration, float(m_end.group(1))), 2)
            if e > s + 0.1:
                silences.append(TimeRange(start_sec=s, end_sec=e))
            current_start = None
    if current_start is not None and total_duration > current_start + 0.1:
        silences.append(TimeRange(start_sec=round(current_start, 2), end_sec=round(total_duration, 2)))
    return silences


def detect_filler_words(transcript: list[SubtitleSegment]) -> list[FillerWordHit]:
    """Locate filler words inside timed transcript segments and estimate sub-segment timestamps."""
    hits: list[FillerWordHit] = []
    for seg in transcript:
        text = seg.text.strip()
        if not text:
            continue
        seg_dur = max(0.1, seg.end_sec - seg.start_sec)
        text_len = max(1, len(text))
        for match in FILLER_REGEX.finditer(text):
            start_ratio = match.start() / text_len
            end_ratio = match.end() / text_len
            est_start = round(seg.start_sec + seg_dur * start_ratio, 2)
            est_end = round(max(est_start + 0.2, min(seg.end_sec, seg.start_sec + seg_dur * end_ratio + 0.15)), 2)
            hits.append(
                FillerWordHit(
                    word=match.group(0).lower(),
                    start_sec=est_start,
                    end_sec=est_end,
                    context=text[:120],
                )
            )
    return hits[:100]
