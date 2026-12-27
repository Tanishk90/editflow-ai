import json
from pathlib import Path
import subprocess

from app.config import settings
from app.services.media import _parse_fps


def extract_extended_metadata(file_path: Path) -> dict:
    """Extract detailed video and audio stream metadata via ffprobe."""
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
        raise ValueError(f"ffprobe failed: {proc.stderr.strip()}")

    data = json.loads(proc.stdout)
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    v_streams = [s for s in streams if s.get("codec_type") == "video"]
    a_streams = [s for s in streams if s.get("codec_type") == "audio"]
    if not v_streams:
        raise ValueError("No video stream found in media file")

    v = v_streams[0]
    width = int(v.get("width") or 0)
    height = int(v.get("height") or 0)
    duration = float(fmt.get("duration") or v.get("duration") or 0.0)
    fps = _parse_fps(v.get("avg_frame_rate") or v.get("r_frame_rate"))
    bitrate = int(fmt.get("bit_rate") or 0)

    a = a_streams[0] if a_streams else None
    return {
        "duration_seconds": round(duration, 2),
        "width": width,
        "height": height,
        "aspect_ratio": round(width / height, 3) if height > 0 else 1.778,
        "fps": fps,
        "video_codec": v.get("codec_name") or "unknown",
        "has_audio": bool(a),
        "audio_codec": a.get("codec_name") if a else None,
        "audio_channels": int(a.get("channels") or 0) if a else 0,
        "audio_sample_rate": int(a.get("sample_rate") or 0) if a else 0,
        "bitrate_kbps": round(bitrate / 1000) if bitrate else None,
        "format_name": str(fmt.get("format_name") or "unknown"),
        "size_bytes": file_path.stat().st_size,
    }
