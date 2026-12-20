"""Shared hand-landmark types and geometry helpers."""

from __future__ import annotations

from dataclasses import dataclass
from math import hypot
from typing import Iterable, Sequence


WRIST = 0
THUMB_CMC = 1
THUMB_MCP = 2
THUMB_IP = 3
THUMB_TIP = 4
INDEX_MCP = 5
INDEX_PIP = 6
INDEX_DIP = 7
INDEX_TIP = 8
MIDDLE_MCP = 9
MIDDLE_PIP = 10
MIDDLE_DIP = 11
MIDDLE_TIP = 12
RING_MCP = 13
RING_PIP = 14
RING_DIP = 15
RING_TIP = 16
PINKY_MCP = 17
PINKY_PIP = 18
PINKY_DIP = 19
PINKY_TIP = 20

HAND_CONNECTIONS: tuple[tuple[int, int], ...] = (
    (0, 1),
    (1, 2),
    (2, 3),
    (3, 4),
    (0, 5),
    (5, 6),
    (6, 7),
    (7, 8),
    (0, 9),
    (9, 10),
    (10, 11),
    (11, 12),
    (0, 13),
    (13, 14),
    (14, 15),
    (15, 16),
    (0, 17),
    (17, 18),
    (18, 19),
    (19, 20),
    (5, 9),
    (9, 13),
    (13, 17),
)


@dataclass(frozen=True)
class Landmark:
    x: float
    y: float
    z: float = 0.0


def as_landmarks(points: Iterable[object]) -> list[Landmark]:
    """Normalize MediaPipe or demo landmark objects into Landmark values."""
    result: list[Landmark] = []
    for point in points:
        result.append(
            Landmark(
                x=float(getattr(point, "x")),
                y=float(getattr(point, "y")),
                z=float(getattr(point, "z", 0.0) or 0.0),
            )
        )
    return result


def distance(a: Landmark, b: Landmark) -> float:
    return hypot(a.x - b.x, a.y - b.y)


def hand_scale(landmarks: Sequence[Landmark]) -> float:
    """Palm size used to make pinch thresholds independent of camera distance."""
    scale = distance(landmarks[WRIST], landmarks[MIDDLE_MCP])
    return scale if scale > 1e-6 else 1e-6


def pinch_ratio(landmarks: Sequence[Landmark], tip_a: int, tip_b: int) -> float:
    return distance(landmarks[tip_a], landmarks[tip_b]) / hand_scale(landmarks)


def pointer_point(landmarks: Sequence[Landmark], pinching: bool) -> tuple[float, float]:
    """Index fingertip while pointing; index knuckle while pinching so clicks stay put."""
    landmark = landmarks[INDEX_MCP] if pinching else landmarks[INDEX_TIP]
    return landmark.x, landmark.y
