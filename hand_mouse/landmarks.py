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

PALM_IDS = (WRIST, INDEX_MCP, MIDDLE_MCP, RING_MCP, PINKY_MCP)

ANCHOR_PALM = "palm"
ANCHOR_INDEX = "index"
ANCHOR_MODES = (ANCHOR_PALM, ANCHOR_INDEX)

# Hands smaller than this in normalized frame coords are too noisy to click from.
MIN_HAND_SCALE = 0.028
# Sideways / edge-on palms collapse in width and make tip distances unreliable.
MIN_PALM_WIDTH_RATIO = 0.28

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
    if scale > 1e-6:
        return scale
    width = distance(landmarks[INDEX_MCP], landmarks[PINKY_MCP])
    return width if width > 1e-6 else 1e-6


def palm_width(landmarks: Sequence[Landmark]) -> float:
    return distance(landmarks[INDEX_MCP], landmarks[PINKY_MCP])


def pinch_ratio(landmarks: Sequence[Landmark], tip_a: int, tip_b: int) -> float:
    """Thumb-to-finger gap divided by palm size, so camera distance cancels out."""
    return distance(landmarks[tip_a], landmarks[tip_b]) / hand_scale(landmarks)


def palm_center(landmarks: Sequence[Landmark]) -> tuple[float, float]:
    """Weighted palm / knuckle center that stays put while fingers curl to pinch."""
    weights = {
        WRIST: 0.18,
        INDEX_MCP: 0.34,
        MIDDLE_MCP: 0.22,
        RING_MCP: 0.14,
        PINKY_MCP: 0.12,
    }
    total = sum(weights.values())
    x = sum(landmarks[index].x * weight for index, weight in weights.items()) / total
    y = sum(landmarks[index].y * weight for index, weight in weights.items()) / total
    return x, y


def _palm_point(landmarks: Sequence[Landmark]) -> Landmark:
    x, y = palm_center(landmarks)
    return Landmark(x, y)


def fingertips_near_palm(landmarks: Sequence[Landmark], *, limit: float = 0.92) -> int:
    palm = _palm_point(landmarks)
    scale = hand_scale(landmarks)
    tips = (INDEX_TIP, MIDDLE_TIP, RING_TIP, PINKY_TIP)
    return sum(1 for tip in tips if distance(landmarks[tip], palm) <= limit * scale)


def is_closed_fist(landmarks: Sequence[Landmark]) -> bool:
    """True when most fingertips, including the index, are curled into the palm."""
    if len(landmarks) < 21:
        return False
    palm = _palm_point(landmarks)
    scale = hand_scale(landmarks)
    index_tucked = distance(landmarks[INDEX_TIP], palm) <= 0.95 * scale
    return index_tucked and fingertips_near_palm(landmarks, limit=0.88) >= 3


def is_resting_hand(landmarks: Sequence[Landmark]) -> bool:
    """True for a closed fist or a loosely resting hand with tucked fingers."""
    if len(landmarks) < 21:
        return False
    if is_closed_fist(landmarks):
        return True
    palm = _palm_point(landmarks)
    scale = hand_scale(landmarks)
    near = fingertips_near_palm(landmarks, limit=0.98)
    thumb_near = distance(landmarks[THUMB_TIP], palm) <= 0.90 * scale
    index_near = distance(landmarks[INDEX_TIP], palm) <= 1.00 * scale
    # A pointing hand keeps the index extended, so it is never "resting".
    if not index_near:
        return False
    return near >= 2 and thumb_near and index_near


def hand_is_sideways(landmarks: Sequence[Landmark]) -> bool:
    """True when the palm is edge-on and tip distances are foreshortened."""
    if len(landmarks) < 21:
        return False
    scale = hand_scale(landmarks)
    return palm_width(landmarks) < MIN_PALM_WIDTH_RATIO * scale


def finger_extended(
    landmarks: Sequence[Landmark],
    tip: int,
    pip: int,
    *,
    ratio: float = 1.08,
) -> bool:
    wrist = landmarks[WRIST]
    return distance(landmarks[tip], wrist) > distance(landmarks[pip], wrist) * ratio


def pointing_pose(landmarks: Sequence[Landmark] | None) -> bool:
    """Index finger up, middle / ring / pinky curled — the move-mouse pose.

    Curl checks stay relaxed so a natural pointing hand still counts.
    """
    if landmarks is None or len(landmarks) < 21:
        return False
    if is_closed_fist(landmarks):
        return False
    index_up = finger_extended(landmarks, INDEX_TIP, INDEX_PIP, ratio=1.03)
    middle_down = not finger_extended(landmarks, MIDDLE_TIP, MIDDLE_PIP, ratio=1.12)
    ring_down = not finger_extended(landmarks, RING_TIP, RING_PIP, ratio=1.12)
    pinky_down = not finger_extended(landmarks, PINKY_TIP, PINKY_PIP, ratio=1.12)
    return index_up and middle_down and ring_down and pinky_down


def hand_ready_for_click(landmarks: Sequence[Landmark] | None) -> bool:
    """Pose and size checks that must pass before a pinch may click."""
    if landmarks is None or len(landmarks) < 21:
        return False
    if hand_scale(landmarks) < MIN_HAND_SCALE:
        return False
    if hand_is_sideways(landmarks):
        return False
    if is_resting_hand(landmarks):
        return False
    return True


def pointer_point(
    landmarks: Sequence[Landmark],
    *,
    anchor_mode: str = ANCHOR_PALM,
    pinching: bool = False,
) -> tuple[float, float]:
    """Return the cursor anchor.

    Palm / knuckle is the default so bending the index finger into a pinch
    does not pull the cursor down. Index fingertip remains available.
    ``pinching`` is accepted for older callers and does not change the palm
    anchor; fingertip mode still uses the index tip.
    """
    _ = pinching
    if anchor_mode == ANCHOR_INDEX:
        landmark = landmarks[INDEX_TIP]
        return landmark.x, landmark.y
    return palm_center(landmarks)
