"""Draw the tracking preview: skeleton, active zone, pinch feedback, FPS."""

from __future__ import annotations

from typing import Sequence

import cv2
import numpy as np

from hand_mouse.landmarks import (
    HAND_CONNECTIONS,
    INDEX_TIP,
    MIDDLE_TIP,
    THUMB_TIP,
    Landmark,
)
from hand_mouse.mapping import active_zone_rect


def draw_preview(
    frame_bgr: np.ndarray,
    landmarks: Sequence[Landmark] | None,
    *,
    margin: float,
    left_pinch: bool,
    right_pinch: bool,
    fps: float,
    status: str,
) -> np.ndarray:
    canvas = frame_bgr.copy()
    height, width = canvas.shape[:2]
    x1, y1, x2, y2 = active_zone_rect(width, height, margin)

    overlay = canvas.copy()
    cv2.rectangle(overlay, (0, 0), (width - 1, height - 1), (12, 14, 18), -1)
    cv2.rectangle(overlay, (x1, y1), (x2, y2), (0, 0, 0), -1)
    canvas = cv2.addWeighted(overlay, 0.28, canvas, 0.72, 0)
    cv2.rectangle(canvas, (x1, y1), (x2, y2), (92, 168, 255), 2, cv2.LINE_AA)
    _corner_marks(canvas, x1, y1, x2, y2)

    if landmarks:
        _draw_skeleton(canvas, landmarks, left_pinch=left_pinch, right_pinch=right_pinch)

    _draw_hud(canvas, fps=fps, status=status, hand_present=bool(landmarks))
    return canvas


def _corner_marks(canvas: np.ndarray, x1: int, y1: int, x2: int, y2: int) -> None:
    length = 16
    color = (140, 210, 255)
    for x, y, dx, dy in (
        (x1, y1, 1, 1),
        (x2, y1, -1, 1),
        (x1, y2, 1, -1),
        (x2, y2, -1, -1),
    ):
        cv2.line(canvas, (x, y), (x + dx * length, y), color, 2, cv2.LINE_AA)
        cv2.line(canvas, (x, y), (x, y + dy * length), color, 2, cv2.LINE_AA)


def _draw_skeleton(
    canvas: np.ndarray,
    landmarks: Sequence[Landmark],
    *,
    left_pinch: bool,
    right_pinch: bool,
) -> None:
    height, width = canvas.shape[:2]
    points = [
        (int(round(lm.x * (width - 1))), int(round(lm.y * (height - 1))))
        for lm in landmarks
    ]
    for a, b in HAND_CONNECTIONS:
        cv2.line(canvas, points[a], points[b], (210, 230, 255), 2, cv2.LINE_AA)
    for index, point in enumerate(points):
        radius = 5 if index in {4, 8, 12} else 3
        color = (80, 220, 255) if index in {4, 8, 12} else (240, 246, 255)
        cv2.circle(canvas, point, radius, color, -1, cv2.LINE_AA)

    if left_pinch:
        cv2.line(canvas, points[THUMB_TIP], points[INDEX_TIP], (80, 220, 120), 3, cv2.LINE_AA)
        cv2.circle(canvas, points[INDEX_TIP], 10, (80, 220, 120), 2, cv2.LINE_AA)
    if right_pinch:
        cv2.line(canvas, points[THUMB_TIP], points[MIDDLE_TIP], (80, 170, 255), 3, cv2.LINE_AA)
        cv2.circle(canvas, points[MIDDLE_TIP], 10, (80, 170, 255), 2, cv2.LINE_AA)


def _draw_hud(canvas: np.ndarray, *, fps: float, status: str, hand_present: bool) -> None:
    label = f"{fps:4.1f} FPS"
    cv2.putText(
        canvas,
        label,
        (12, 26),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.62,
        (230, 236, 245),
        2,
        cv2.LINE_AA,
    )
    hand_label = "Hand locked" if hand_present else "Show your hand"
    cv2.putText(
        canvas,
        hand_label,
        (12, canvas.shape[0] - 16),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (190, 210, 230),
        1,
        cv2.LINE_AA,
    )
    _ = status
