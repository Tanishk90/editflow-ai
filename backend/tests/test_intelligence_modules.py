import subprocess

from app.config import settings
from app.schemas import SubtitleSegment
from app.services.intelligence.audio_analysis import detect_filler_words, detect_silences
from app.services.intelligence.pipeline import run_video_intelligence
from tests.generate_sample_video import generate_sample_mp4


def test_intelligence_pipeline_with_audio_and_silence(tmp_path):
    vid = generate_sample_mp4(tmp_path / "intel.mp4", duration_sec=6.0)
    report = run_video_intelligence(vid, tmp_path / "work")

    assert report.metadata["width"] == 640
    assert report.metadata["height"] == 360
    assert report.metadata["has_audio"] is True
    assert len(report.scenes) >= 1
    assert len(report.silences) >= 1  # generate_sample_mp4 has a 1.8s silence gap (2.5s..4.3s)
    assert len(report.transcript) >= 1
    assert len(report.important_moments) >= 1
    assert report.face_tracking.sampled_frames >= 1


def test_intelligence_pipeline_missing_audio_graceful(tmp_path):
    silent_vid = tmp_path / "no_audio.mp4"
    subprocess.run(
        [
            settings.FFMPEG_BIN,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=4:size=640x360:rate=24",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(silent_vid),
        ],
        check=True,
        capture_output=True,
    )
    report = run_video_intelligence(silent_vid, tmp_path / "work_silent")
    assert report.metadata["has_audio"] is False
    assert report.transcript == []
    assert report.silences == []
    assert report.transcription_warning is not None
    assert "no audio" in report.transcription_warning.lower()
    assert len(report.scenes) >= 1


def test_filler_word_detection_timestamps():
    transcript = [
        SubtitleSegment(start_sec=0.0, end_sec=4.0, text="So um today we are basically fixing this"),
        SubtitleSegment(start_sec=4.2, end_sec=8.0, text="Remember the most important step is testing"),
    ]
    hits = detect_filler_words(transcript)
    words = {h.word for h in hits}
    assert "um" in words
    assert "basically" in words
    for h in hits:
        assert 0.0 <= h.start_sec < h.end_sec <= 8.0


def test_intelligence_pipeline_webm_and_mov_formats(tmp_path):
    mp4 = generate_sample_mp4(tmp_path / "src.mp4", duration_sec=3.0)
    mov = tmp_path / "src.mov"
    webm = tmp_path / "src.webm"

    subprocess.run([settings.FFMPEG_BIN, "-y", "-i", str(mp4), "-c", "copy", str(mov)], check=True, capture_output=True)
    subprocess.run(
        [settings.FFMPEG_BIN, "-y", "-i", str(mp4), "-c:v", "libvpx", "-c:a", "libopus", str(webm)],
        check=True,
        capture_output=True,
    )

    rep_mov = run_video_intelligence(mov, tmp_path / "w_mov")
    rep_webm = run_video_intelligence(webm, tmp_path / "w_webm")
    assert rep_mov.metadata["duration_seconds"] >= 2.5
    assert rep_webm.metadata["duration_seconds"] >= 2.5
