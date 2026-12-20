"""Synthetic webcam frames and a matching animated hand for --demo mode."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from hand_mouse.landmarks import Landmark


# Canonical open-palm layout in normalized hand space (origin near the wrist).
_BASE_HAND: tuple[tuple[float, float], ...] = (
    (0.00, 0.00),  # wrist
    (-0.10, -0.08),
    (-0.18, -0.16),
    (-0.24, -0.24),
    (-0.28, -0.32),  # thumb tip
    (-0.08, -0.22),
    (-0.10, -0.36),
    (-0.11, -0.46),
    (-0.12, -0.56),  # index tip
    (0.00, -0.24),
    (0.00, -0.40),
    (0.00, -0.52),
    (0.00, -0.62),  # middle tip
    (0.08, -0.22),
    (0.10, -0.36),
    (0.11, -0.46),
    (0.12, -0.54),  # ring tip
    (0.16, -0.18),
    (0.20, -0.30),
    (0.22, -0.38),
    (0.24, -0.46),  # pinky tip
)


@dataclass
class DemoSample:
    frame_bgr: np.ndarray
    landmarks: list[Landmark]
    timestamp: float


class DemoHandSource:
    """Animated hand that sweeps the frame and periodically pinches."""

    def __init__(self, width: int = 640, height: int = 480) -> None:
        self.width = width
        self.height = height
        self._t0: float | None = None

    def read(self, timestamp: float) -> DemoSample:
        if self._t0 is None:
            self._t0 = timestamp
        t = timestamp - self._t0
        landmarks = self._landmarks_at(t)
        frame = self._render(landmarks, t)
        return DemoSample(frame_bgr=frame, landmarks=landmarks, timestamp=timestamp)

    def _landmarks_at(self, t: float) -> list[Landmark]:
        # Slow figure-eight so the preview looks alive and reaches the zone edges.
        cx = 0.50 + 0.22 * math.sin(t * 0.55)
        cy = 0.58 + 0.12 * math.sin(t * 0.90 + 0.4)
        scale = 0.42

        # Pinch cycle: open, left pinch, open, right pinch.
        cycle = t % 6.0
        left_pinch = 1.55 <= cycle <= 2.05 or 3.55 <= cycle <= 3.78 or 3.95 <= cycle <= 4.18
        right_pinch = 5.05 <= cycle <= 5.45
        drag_hold = 2.35 <= cycle <= 3.15

        points: list[Landmark] = []
        for index, (hx, hy) in enumerate(_BASE_HAND):
            x = cx + hx * scale
            y = cy + hy * scale
            if (left_pinch or drag_hold) and index in {4, 6, 7, 8}:
                # Meet at one pinch point. The index curls down; the palm stays put.
                pinch_x, pinch_y = -0.20, -0.38
                if index == 4:
                    x = cx + pinch_x * scale
                    y = cy + pinch_y * scale
                else:
                    curl = {6: 0.40, 7: 0.70, 8: 1.0}[index]
                    x = cx + (hx * (1.0 - curl) + pinch_x * curl) * scale
                    y = cy + (hy * (1.0 - curl) + pinch_y * curl) * scale
            if right_pinch and index == 4:
                mx, my = _BASE_HAND[12]
                x = cx + mx * scale
                y = cy + my * scale
            if right_pinch and index == 8:
                # Curl the index finger away so a middle pinch is unambiguous.
                x = cx + hx * scale
                y = cy + (hy + 0.16) * scale
            points.append(Landmark(x=x, y=y, z=0.0))
        return points

    def _render(self, landmarks: list[Landmark], t: float) -> np.ndarray:
        frame = np.zeros((self.height, self.width, 3), dtype=np.uint8)
        # Soft studio backdrop so the preview reads as a camera feed.
        yy = np.linspace(28, 52, self.height, dtype=np.float32)[:, None]
        xx = np.linspace(18, 36, self.width, dtype=np.float32)[None, :]
        frame[:, :, 0] = np.clip(yy + xx * 0.15, 0, 255).astype(np.uint8)
        frame[:, :, 1] = np.clip(yy * 0.85 + 8, 0, 255).astype(np.uint8)
        frame[:, :, 2] = np.clip(xx + 22, 0, 255).astype(np.uint8)

        # Faint desk grid.
        for x in range(0, self.width, 40):
            frame[:, x] = np.clip(frame[:, x].astype(np.int16) + 8, 0, 255).astype(np.uint8)
        for y in range(0, self.height, 40):
            frame[y, :] = np.clip(frame[y, :].astype(np.int16) + 8, 0, 255).astype(np.uint8)

        # Draw a simple palm so the skeleton sits on a visible hand.
        palm = np.array(
            [
                _px(landmarks[0], self.width, self.height),
                _px(landmarks[5], self.width, self.height),
                _px(landmarks[9], self.width, self.height),
                _px(landmarks[13], self.width, self.height),
                _px(landmarks[17], self.width, self.height),
            ],
            dtype=np.int32,
        )
        import cv2

        cv2.fillConvexPoly(frame, palm, (62, 92, 128))
        for tip, mcp in ((4, 2), (8, 5), (12, 9), (16, 13), (20, 17)):
            cv2.line(
                frame,
                _px(landmarks[mcp], self.width, self.height),
                _px(landmarks[tip], self.width, self.height),
                (70, 104, 142),
                10,
                cv2.LINE_AA,
            )
        _ = t
        return frame


def _px(landmark: Landmark, width: int, height: int) -> tuple[int, int]:
    return int(round(landmark.x * (width - 1))), int(round(landmark.y * (height - 1)))
