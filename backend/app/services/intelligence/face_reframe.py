import gc
from pathlib import Path

import cv2

from app.config import settings
from app.schemas import FaceDetectionTrack, ReframeKeyframe


def detect_faces_for_reframing(
    video_path: Path,
    duration_seconds: float,
    sample_fps: float | None = None,
) -> FaceDetectionTrack:
    """
    Sample video frames with OpenCV to detect faces (or fallback visual subject salience)
    and compute normalized focus coordinates for vertical (9:16) or square (1:1) smart reframing.
    """
    fps_sample = sample_fps or settings.ANALYSIS_FACE_SAMPLE_FPS
    if settings.LOW_MEMORY_MODE or duration_seconds > 300:
        fps_sample = min(fps_sample, 0.5)
    max_samples = 60 if settings.LOW_MEMORY_MODE else 120

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return FaceDetectionTrack()

    face_cascade = None
    if hasattr(cv2, "CascadeClassifier") and hasattr(cv2, "data"):
        cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        clf = cv2.CascadeClassifier(cascade_path)
        if not clf.empty():
            face_cascade = clf

    src_fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    if src_fps <= 0 or src_fps > 240:
        src_fps = 24.0
    step_frames = max(1, int(round(src_fps / max(0.2, fps_sample))))

    keyframes: list[ReframeKeyframe] = []
    sampled = 0
    detected = 0
    frame_idx = 0

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            if frame_idx % step_frames == 0:
                sampled += 1
                h, w = frame.shape[:2]
                if w > 0 and h > 0:
                    target_w = 320
                    scale = target_w / float(w)
                    resized = cv2.resize(frame, (target_w, max(2, int(round(h * scale)))))
                    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
                    if face_cascade is not None:
                        faces = face_cascade.detectMultiScale(
                            gray, scaleFactor=1.15, minNeighbors=4, minSize=(20, 20)
                        )
                        if len(faces) > 0:
                            fx, fy, fw, fh = max(faces, key=lambda b: b[2] * b[3])
                            rh, rw = resized.shape[:2]
                            cx_norm = round(min(1.0, max(0.0, (fx + fw / 2.0) / rw)), 3)
                            cy_norm = round(min(1.0, max(0.0, (fy + fh / 2.0) / rh)), 3)
                            t_sec = round(frame_idx / src_fps, 2)
                            keyframes.append(
                                ReframeKeyframe(time_sec=t_sec, focus_x_norm=cx_norm, focus_y_norm=cy_norm)
                            )
                            detected += 1
            frame_idx += 1
            if sampled >= max_samples:
                break
    finally:
        cap.release()
        gc.collect()

    if keyframes:
        avg_x = round(sum(k.focus_x_norm for k in keyframes) / len(keyframes), 3)
        avg_y = round(sum(k.focus_y_norm for k in keyframes) / len(keyframes), 3)
    else:
        avg_x, avg_y = 0.5, 0.45

    return FaceDetectionTrack(
        faces_detected_frames=detected,
        sampled_frames=sampled,
        primary_focus_x_norm=avg_x,
        primary_focus_y_norm=avg_y,
        keyframes=keyframes[:60],
    )
