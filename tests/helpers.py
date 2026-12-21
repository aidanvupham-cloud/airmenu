"""Shared landmark fixtures for gesture tests."""

from __future__ import annotations

from hand_mouse.landmarks import Landmark


def _blank_hand() -> list[Landmark]:
    return [Landmark(0.50, 0.80) for _ in range(21)]


def _set_palm(landmarks: list[Landmark]) -> None:
    landmarks[0] = Landmark(0.50, 0.82)  # wrist
    landmarks[5] = Landmark(0.44, 0.64)  # index MCP
    landmarks[9] = Landmark(0.50, 0.62)  # middle MCP → scale 0.20
    landmarks[13] = Landmark(0.56, 0.64)
    landmarks[17] = Landmark(0.62, 0.66)
    landmarks[1] = Landmark(0.44, 0.76)
    landmarks[2] = Landmark(0.40, 0.70)
    landmarks[3] = Landmark(0.38, 0.64)


def make_open_palm(
    *,
    left_gap: float = 0.90,
    right_gap: float = 1.10,
    ring_gap: float = 1.20,
) -> list[Landmark]:
    """Open palm with every finger extended."""
    landmarks = _blank_hand()
    _set_palm(landmarks)
    landmarks[6] = Landmark(0.43, 0.52)
    landmarks[7] = Landmark(0.42, 0.46)
    landmarks[8] = Landmark(0.42, 0.40)
    landmarks[10] = Landmark(0.50, 0.50)
    landmarks[11] = Landmark(0.50, 0.44)
    landmarks[12] = Landmark(0.50, 0.38)
    landmarks[14] = Landmark(0.57, 0.52)
    landmarks[15] = Landmark(0.58, 0.46)
    landmarks[16] = Landmark(0.58, 0.42)
    landmarks[18] = Landmark(0.64, 0.56)
    landmarks[19] = Landmark(0.66, 0.50)
    landmarks[20] = Landmark(0.68, 0.46)
    # Keep the thumb off the index and middle so an open palm is not a pinch.
    landmarks[4] = Landmark(0.28, 0.58)
    _ = (left_gap, right_gap, ring_gap)
    return landmarks


def make_pointing_hand(
    *,
    left_gap: float = 0.90,
    right_gap: float = 1.10,
    ring_gap: float = 1.20,
) -> list[Landmark]:
    """Index up, middle / ring / pinky curled — Aidan's move pose."""
    landmarks = _blank_hand()
    _set_palm(landmarks)
    landmarks[6] = Landmark(0.43, 0.52)
    landmarks[7] = Landmark(0.42, 0.46)
    landmarks[8] = Landmark(0.42, 0.40)
    # Curled fingers: tips sit closer to the wrist than the PIPs.
    landmarks[10] = Landmark(0.50, 0.54)
    landmarks[11] = Landmark(0.49, 0.62)
    landmarks[12] = Landmark(0.48, 0.72)
    landmarks[14] = Landmark(0.57, 0.56)
    landmarks[15] = Landmark(0.59, 0.64)
    landmarks[16] = Landmark(0.60, 0.74)
    landmarks[18] = Landmark(0.64, 0.58)
    landmarks[19] = Landmark(0.67, 0.66)
    landmarks[20] = Landmark(0.70, 0.76)
    return _place_thumb(landmarks, left_gap=left_gap, right_gap=right_gap, ring_gap=ring_gap)


def make_hand(
    *,
    left_gap: float = 0.90,
    right_gap: float = 1.10,
    ring_gap: float = 1.20,
) -> list[Landmark]:
    """Default fixture is the pointing pose used for cursor movement."""
    return make_pointing_hand(left_gap=left_gap, right_gap=right_gap, ring_gap=ring_gap)


def _place_thumb(
    landmarks: list[Landmark],
    *,
    left_gap: float,
    right_gap: float,
    ring_gap: float,
) -> list[Landmark]:
    scale = 0.20
    index_tip = landmarks[8]
    middle_tip = landmarks[12]
    ring_tip = landmarks[16]
    if right_gap < left_gap and right_gap <= ring_gap:
        landmarks[4] = Landmark(middle_tip.x + right_gap * scale, middle_tip.y)
        landmarks[8] = Landmark(0.36, 0.40)
    elif ring_gap < left_gap and ring_gap < right_gap:
        landmarks[4] = Landmark(ring_tip.x + ring_gap * scale, ring_tip.y)
        landmarks[8] = Landmark(0.36, 0.40)
    else:
        landmarks[4] = Landmark(index_tip.x + left_gap * scale, index_tip.y)
    return landmarks


def with_overrides(landmarks: list[Landmark], overrides: dict[int, tuple[float, float, float]]) -> list[Landmark]:
    updated = list(landmarks)
    for index, (x, y, z) in overrides.items():
        updated[index] = Landmark(x, y, z)
    return updated


def scale_hand(
    landmarks: list[Landmark],
    factor: float,
    origin: tuple[float, float] = (0.50, 0.70),
) -> list[Landmark]:
    """Shrink or grow a hand around a point, as if the camera distance changed."""
    ox, oy = origin
    return [
        Landmark(ox + (lm.x - ox) * factor, oy + (lm.y - oy) * factor, lm.z)
        for lm in landmarks
    ]


def translate_hand(landmarks: list[Landmark], dx: float, dy: float) -> list[Landmark]:
    return [Landmark(lm.x + dx, lm.y + dy, lm.z) for lm in landmarks]


def make_fist() -> list[Landmark]:
    """Closed fist: fingertips tucked into the palm, thumb against the index."""
    hand = make_pointing_hand(left_gap=0.90)
    tips = {
        4: (0.48, 0.70),
        8: (0.47, 0.68),
        12: (0.50, 0.67),
        16: (0.53, 0.68),
        20: (0.56, 0.70),
    }
    for index, (x, y) in tips.items():
        hand[index] = Landmark(x, y)
    return hand


def make_resting_hand() -> list[Landmark]:
    """Loosely resting hand with the thumb parked against the index finger."""
    hand = make_pointing_hand(left_gap=0.90)
    tips = {
        4: (0.47, 0.71),
        8: (0.46, 0.69),
        12: (0.51, 0.68),
        16: (0.55, 0.70),
        20: (0.58, 0.73),
    }
    for index, (x, y) in tips.items():
        hand[index] = Landmark(x, y)
    return hand


def make_drag_pinch() -> list[Landmark]:
    """Thumb + middle pinch used for click-and-drag."""
    return make_pointing_hand(left_gap=0.95, right_gap=0.14, ring_gap=1.20)


def make_ring_pinch() -> list[Landmark]:
    """Thumb + ring pinch used for right click."""
    return make_pointing_hand(left_gap=0.95, right_gap=1.10, ring_gap=0.14)
