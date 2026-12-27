from collections.abc import Callable
from pathlib import Path

from app.schemas import VideoIntelligenceReport
from app.services.intelligence.audio_analysis import detect_filler_words, detect_silences
from app.services.intelligence.face_reframe import detect_faces_for_reframing
from app.services.intelligence.metadata import extract_extended_metadata
from app.services.intelligence.moments import detect_important_moments
from app.services.intelligence.scenes import detect_scenes
from app.services.intelligence.transcription import transcribe_video_with_timestamps


def run_video_intelligence(
    video_path: Path,
    work_dir: Path,
    language: str = "en",
    on_progress: Callable[[int, str], None] | None = None,
) -> VideoIntelligenceReport:
    """
    Execute the modular AI Video Intelligence pipeline:
      1. Metadata extraction
      2. Scene detection (PySceneDetect)
      3. Speech transcription (Whisper / local VAD fallback)
      4. Silence & filler-word detection
      5. Face detection & smart reframe tracking (OpenCV)
      6. Important-moment ranking
    """
    def report(pct: int, step: str) -> None:
        if on_progress:
            on_progress(pct, step)

    work_dir.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []

    report(10, "Extracting video metadata")
    meta = extract_extended_metadata(video_path)
    duration_sec = float(meta.get("duration_seconds") or 0.0)
    has_audio = bool(meta.get("has_audio"))

    report(28, "Detecting visual scenes (PySceneDetect)")
    scenes = detect_scenes(video_path, duration_sec)

    report(48, "Transcribing speech with timestamps")
    transcript, stt_provider, stt_warning = transcribe_video_with_timestamps(
        video_path=video_path,
        work_dir=work_dir,
        duration_sec=duration_sec,
        has_audio=has_audio,
        language=language,
    )
    if stt_warning:
        warnings.append(stt_warning)

    report(66, "Detecting silences & filler words")
    silences = detect_silences(video_path, duration_sec, has_audio=has_audio)
    filler_words = detect_filler_words(transcript)

    report(82, "Detecting faces for smart reframing")
    try:
        face_tracking = detect_faces_for_reframing(video_path, duration_sec)
    except Exception as exc:
        warnings.append(f"Face detection fallback to center focus ({exc})")
        from app.schemas import FaceDetectionTrack
        face_tracking = FaceDetectionTrack()

    report(92, "Ranking important moments")
    moments = detect_important_moments(duration_sec, scenes, transcript)

    report(100, "Analysis complete")
    return VideoIntelligenceReport(
        metadata=meta,
        scenes=scenes,
        transcript=transcript,
        transcription_provider=stt_provider,
        transcription_warning=stt_warning,
        silences=silences,
        filler_words=filler_words,
        important_moments=moments,
        face_tracking=face_tracking,
        warnings=warnings,
    )
