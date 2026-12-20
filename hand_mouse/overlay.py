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


CYAN = (70, 168, 196)  # BGR for warm gold #C4A846
AMBER = (48, 150, 214)  # BGR for amber #D69630
NAVY = (42, 40, 36)


def draw_preview(
    frame_bgr: np.ndarray,
    landmarks: Sequence[Landmark] | None,
    *,
    margin: float,
    left_pinch: bool,
    right_pinch: bool,
    fps: float,
    status: str,
    cursor_locked: bool = False,
    pinch_percent: float = 0.0,
    anchor: tuple[float, float] | None = None,
) -> np.ndarray:
    canvas = frame_bgr.copy()
    height, width = canvas.shape[:2]
    x1, y1, x2, y2 = active_zone_rect(width, height, margin)

    overlay = canvas.copy()
    cv2.rectangle(overlay, (0, 0), (width - 1, height - 1), NAVY, -1)
    cv2.rectangle(overlay, (x1, y1), (x2, y2), (0, 0, 0), -1)
    canvas = cv2.addWeighted(overlay, 0.34, canvas, 0.66, 0)
    cv2.rectangle(canvas, (x1, y1), (x2, y2), CYAN, 2, cv2.LINE_AA)
    _corner_marks(canvas, x1, y1, x2, y2)
    _draw_grid(canvas, x1, y1, x2, y2)

    if landmarks:
        _draw_skeleton(canvas, landmarks, left_pinch=left_pinch, right_pinch=right_pinch)
        if anchor is not None:
            ax = int(round(anchor[0] * (width - 1)))
            ay = int(round(anchor[1] * (height - 1)))
            _draw_reticle(canvas, ax, ay, locked=cursor_locked)
            _draw_pinch_rings(
                canvas,
                landmarks,
                pinch_percent=pinch_percent,
                left_pinch=left_pinch,
                right_pinch=right_pinch,
            )

    _draw_hud(canvas, fps=fps, status=status, hand_present=bool(landmarks), locked=cursor_locked)
    return canvas


def _draw_grid(canvas: np.ndarray, x1: int, y1: int, x2: int, y2: int) -> None:
    color = (70, 48, 18)
    step = 36
    for x in range(x1, x2, step):
        cv2.line(canvas, (x, y1), (x, y2), color, 1, cv2.LINE_AA)
    for y in range(y1, y2, step):
        cv2.line(canvas, (x1, y), (x2, y), color, 1, cv2.LINE_AA)


def _corner_marks(canvas: np.ndarray, x1: int, y1: int, x2: int, y2: int) -> None:
    length = 18
    color = CYAN
    for x, y, dx, dy in (
        (x1, y1, 1, 1),
        (x2, y1, -1, 1),
        (x1, y2, 1, -1),
        (x2, y2, -1, -1),
    ):
        cv2.line(canvas, (x, y), (x + dx * length, y), color, 2, cv2.LINE_AA)
        cv2.line(canvas, (x, y), (x, y + dy * length), color, 2, cv2.LINE_AA)


def _draw_reticle(canvas: np.ndarray, x: int, y: int, *, locked: bool) -> None:
    color = AMBER if locked else CYAN
    cv2.circle(canvas, (x, y), 22, color, 1, cv2.LINE_AA)
    cv2.circle(canvas, (x, y), 8, color, 1, cv2.LINE_AA)
    cv2.line(canvas, (x - 28, y), (x - 12, y), color, 1, cv2.LINE_AA)
    cv2.line(canvas, (x + 12, y), (x + 28, y), color, 1, cv2.LINE_AA)
    cv2.line(canvas, (x, y - 28), (x, y - 12), color, 1, cv2.LINE_AA)
    cv2.line(canvas, (x, y + 12), (x, y + 28), color, 1, cv2.LINE_AA)


def _draw_pinch_rings(
    canvas: np.ndarray,
    landmarks: Sequence[Landmark],
    *,
    pinch_percent: float,
    left_pinch: bool,
    right_pinch: bool,
) -> None:
    height, width = canvas.shape[:2]
    tx = int(round(landmarks[THUMB_TIP].x * (width - 1)))
    ty = int(round(landmarks[THUMB_TIP].y * (height - 1)))
    ix = int(round(landmarks[INDEX_TIP].x * (width - 1)))
    iy = int(round(landmarks[INDEX_TIP].y * (height - 1)))
    cx, cy = (tx + ix) // 2, (ty + iy) // 2
    radius = int(28 - 16 * max(0.0, min(pinch_percent, 1.0)))
    color = AMBER if (left_pinch or right_pinch) else CYAN
    cv2.circle(canvas, (cx, cy), max(radius, 8), color, 2, cv2.LINE_AA)
    cv2.circle(canvas, (cx, cy), max(radius + 8, 14), color, 1, cv2.LINE_AA)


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
        cv2.line(canvas, points[a], points[b], (255, 220, 140), 2, cv2.LINE_AA)
    for index, point in enumerate(points):
        radius = 5 if index in {4, 8, 12} else 3
        color = CYAN if index in {4, 8, 12} else (255, 236, 210)
        cv2.circle(canvas, point, radius, color, -1, cv2.LINE_AA)

    if left_pinch:
        cv2.line(canvas, points[THUMB_TIP], points[INDEX_TIP], AMBER, 3, cv2.LINE_AA)
        cv2.circle(canvas, points[INDEX_TIP], 10, AMBER, 2, cv2.LINE_AA)
    if right_pinch:
        cv2.line(canvas, points[THUMB_TIP], points[MIDDLE_TIP], CYAN, 3, cv2.LINE_AA)
        cv2.circle(canvas, points[MIDDLE_TIP], 10, CYAN, 2, cv2.LINE_AA)


def _draw_hud(
    canvas: np.ndarray,
    *,
    fps: float,
    status: str,
    hand_present: bool,
    locked: bool,
) -> None:
    cv2.putText(
        canvas,
        f"{fps:4.1f} FPS",
        (12, 26),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.62,
        CYAN,
        2,
        cv2.LINE_AA,
    )
    hand_label = "HAND LOCKED" if hand_present else "SHOW YOUR HAND"
    if locked:
        hand_label = "PRE-PINCH LOCK"
    cv2.putText(
        canvas,
        hand_label,
        (12, canvas.shape[0] - 16),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        AMBER if locked else (230, 220, 180),
        1,
        cv2.LINE_AA,
    )
    _ = status
