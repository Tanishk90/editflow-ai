import gc
from pathlib import Path

from scenedetect import ContentDetector, SceneManager, open_video

from app.config import settings
from app.schemas import SceneSegment


def detect_scenes(
    video_path: Path,
    duration_seconds: float,
    threshold: float = 27.0,
) -> list[SceneSegment]:
    """Detect visual scene boundaries using PySceneDetect ContentDetector."""
    if duration_seconds <= 0.5:
        return [
            SceneSegment(
                scene_index=0,
                start_sec=0.0,
                end_sec=round(max(0.5, duration_seconds), 2),
                duration_sec=round(max(0.5, duration_seconds), 2),
            )
        ]

    try:
        video = open_video(str(video_path))
        scene_manager = SceneManager()
        scene_manager.add_detector(ContentDetector(threshold=threshold, min_scene_len=15))

        # Skip intermediate frames to keep CPU and RAM low on free-tier containers
        if settings.LOW_MEMORY_MODE:
            frame_skip = 3 if duration_seconds > 120 else 1
        else:
            frame_skip = 2 if duration_seconds > 300 else 0
        scene_manager.detect_scenes(video=video, frame_skip=frame_skip, show_progress=False)
        scene_list = scene_manager.get_scene_list()
        del video, scene_manager
    except Exception:
        scene_list = []
    finally:
        gc.collect()

    if not scene_list:
        return [
            SceneSegment(
                scene_index=0,
                start_sec=0.0,
                end_sec=round(duration_seconds, 2),
                duration_sec=round(duration_seconds, 2),
            )
        ]

    segments: list[SceneSegment] = []
    for idx, (start_tc, end_tc) in enumerate(scene_list[:200]):
        s = round(max(0.0, start_tc.get_seconds()), 2)
        e = round(min(duration_seconds, end_tc.get_seconds()), 2)
        if e > s + 0.1:
            segments.append(
                SceneSegment(
                    scene_index=idx,
                    start_sec=s,
                    end_sec=e,
                    duration_sec=round(e - s, 2),
                )
            )

    if not segments:
        return [
            SceneSegment(
                scene_index=0,
                start_sec=0.0,
                end_sec=round(duration_seconds, 2),
                duration_sec=round(duration_seconds, 2),
            )
        ]
    return segments
