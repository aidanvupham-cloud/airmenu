"""MediaPipe Tasks HandLandmarker wrapper (no deprecated mp.solutions.hands)."""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np

from hand_mouse.landmarks import Landmark, as_landmarks

# v1 / v2 used 0.55. Later AirMenu builds raised this and made fingers harder to lock.
TRACKING_CONFIDENCE = 0.55


def next_video_timestamp_ms(last_timestamp_ms: int, now_s: float | None = None) -> int:
    """Strictly increasing integer milliseconds for MediaPipe VIDEO mode."""
    clock = time.monotonic() if now_s is None else float(now_s)
    now_ms = int(clock * 1000)
    return max(now_ms, int(last_timestamp_ms) + 1)


class HandTracker:
    def __init__(self, model_path: Path) -> None:
        import mediapipe as mp
        from mediapipe.tasks.python import vision

        self._mp = mp
        options = vision.HandLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=1,
            min_hand_detection_confidence=TRACKING_CONFIDENCE,
            min_hand_presence_confidence=TRACKING_CONFIDENCE,
            min_tracking_confidence=TRACKING_CONFIDENCE,
        )
        self._landmarker = vision.HandLandmarker.create_from_options(options)
        self._last_timestamp_ms = -1

    def detect(self, frame_bgr: np.ndarray, timestamp_s: float) -> list[Landmark] | None:
        _ = timestamp_s
        rgb = frame_bgr[:, :, ::-1].copy()
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        timestamp_ms = next_video_timestamp_ms(self._last_timestamp_ms)
        self._last_timestamp_ms = timestamp_ms
        result = self._landmarker.detect_for_video(image, timestamp_ms)
        if not result.hand_landmarks:
            return None
        return as_landmarks(result.hand_landmarks[0])

    def close(self) -> None:
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None
