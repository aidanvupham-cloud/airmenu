"""Shared landmark fixtures for gesture tests."""

from __future__ import annotations

from hand_mouse.landmarks import Landmark


def make_hand(
    *,
    left_gap: float = 0.90,
    right_gap: float = 1.10,
) -> list[Landmark]:
    """Build a 21-point hand with a unit palm and controllable pinch gaps.

    ``left_gap`` / ``right_gap`` are distances from the thumb tip to the
    index / middle tips, expressed as a fraction of palm size.
    """
    landmarks = [Landmark(0.50, 0.80) for _ in range(21)]
    landmarks[0] = Landmark(0.50, 0.82)  # wrist
    landmarks[9] = Landmark(0.50, 0.62)  # middle MCP → scale 0.20
    scale = 0.20
    landmarks[5] = Landmark(0.44, 0.64)
    landmarks[8] = Landmark(0.42, 0.40)  # index tip
    landmarks[12] = Landmark(0.58, 0.38)  # middle tip, kept apart from the index
    landmarks[16] = Landmark(0.64, 0.44)
    landmarks[20] = Landmark(0.70, 0.50)

    if right_gap < left_gap:
        # Thumb approaches the middle finger; index stays open.
        landmarks[4] = Landmark(landmarks[12].x + right_gap * scale, landmarks[12].y)
        landmarks[8] = Landmark(0.36, 0.40)
    else:
        landmarks[4] = Landmark(landmarks[8].x + left_gap * scale, landmarks[8].y)
        # Keep the middle tip far enough that an open or left-pinch pose
        # cannot be mistaken for a right pinch.
        landmarks[12] = Landmark(landmarks[4].x + max(right_gap, 0.85) * scale, landmarks[12].y)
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


def make_fist() -> list[Landmark]:
    """Closed fist: fingertips tucked into the palm, thumb against the index."""
    hand = make_hand(left_gap=0.90)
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
    hand = make_hand(left_gap=0.90)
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
