from pathlib import Path
import subprocess

from PIL import Image, ImageDraw

from app.config import settings


def generate_sample_mp4(out_path: Path, duration_sec: float = 8.0) -> Path:
    """Create a realistic sample MP4 with tone + 1.5s silence pause + tone."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # 2.5s tone, 1.8s silence, 3.7s tone (or scaled)
    cmd = [
        settings.FFMPEG_BIN,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=duration={duration_sec}:size=640x360:rate=24",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:duration={duration_sec}",
        "-af",
        "volume=enable='between(t,2.5,4.3)':volume=0",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(out_path),
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return out_path


def generate_long_mp4(out_path: Path, duration_sec: int) -> Path:
    """Generate a fast low-res valid MP4 of arbitrary duration (e.g., 20 min) for validation tests."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        settings.FFMPEG_BIN,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=0x1e1b4b:s=64x64:r=1:d={duration_sec}",
        "-f",
        "lavfi",
        "-i",
        f"anullsrc=r=8000:cl=mono:d={duration_sec}",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-c:a",
        "aac",
        "-shortest",
        str(out_path),
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return out_path


def generate_sample_logo(out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", (128, 128), (124, 58, 237, 230))
    draw = ImageDraw.Draw(img)
    draw.rectangle([16, 16, 112, 112], outline=(255, 255, 255, 255), width=6)
    img.save(out_path, format="PNG")
    return out_path


def generate_sample_music(out_path: Path, duration_sec: float = 10.0) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        settings.FFMPEG_BIN,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=220:duration={duration_sec}",
        "-c:a",
        "libmp3lame",
        str(out_path),
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return out_path
