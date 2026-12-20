"""Two-finger touch-scroll and swipe-down menu summon detection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from hand_mouse.landmarks import (
    INDEX_PIP,
    INDEX_TIP,
    MIDDLE_PIP,
    MIDDLE_TIP,
    PINKY_PIP,
    PINKY_TIP,
    RING_PIP,
    RING_TIP,
    THUMB_TIP,
    WRIST,
    Landmark,
    distance,
    palm_center,
    pinch_ratio,
)


def finger_extended(
    landmarks: Sequence[Landmark],
    tip: int,
    pip: int,
    *,
    ratio: float = 1.08,
) -> bool:
    wrist = landmarks[WRIST]
    return distance(landmarks[tip], wrist) > distance(landmarks[pip], wrist) * ratio


def two_finger_pose(landmarks: Sequence[Landmark], *, pinch_limit: float = 0.55) -> bool:
    if len(landmarks) < 21:
        return False
    if not finger_extended(landmarks, INDEX_TIP, INDEX_PIP):
        return False
    if not finger_extended(landmarks, MIDDLE_TIP, MIDDLE_PIP):
        return False
    # An open palm also extends index and middle; require ring and pinky curled
    # so ordinary pointing does not start a scroll.
    if finger_extended(landmarks, RING_TIP, RING_PIP):
        return False
    if finger_extended(landmarks, PINKY_TIP, PINKY_PIP):
        return False
    if pinch_ratio(landmarks, THUMB_TIP, INDEX_TIP) < pinch_limit:
        return False
    if pinch_ratio(landmarks, THUMB_TIP, MIDDLE_TIP) < pinch_limit:
        return False
    return True


def swipe_pose(landmarks: Sequence[Landmark], *, pinch_limit: float = 0.62) -> bool:
    """Index + middle extended is enough; an open-hand flick also counts."""
    if len(landmarks) < 21:
        return False
    if not finger_extended(landmarks, INDEX_TIP, INDEX_PIP, ratio=1.04):
        return False
    if not finger_extended(landmarks, MIDDLE_TIP, MIDDLE_PIP, ratio=1.04):
        return False
    if pinch_ratio(landmarks, THUMB_TIP, INDEX_TIP) < pinch_limit:
        return False
    if pinch_ratio(landmarks, THUMB_TIP, MIDDLE_TIP) < pinch_limit:
        return False
    return True


def two_finger_point(landmarks: Sequence[Landmark]) -> tuple[float, float]:
    x = (landmarks[INDEX_TIP].x + landmarks[MIDDLE_TIP].x) * 0.5
    y = (landmarks[INDEX_TIP].y + landmarks[MIDDLE_TIP].y) * 0.5
    return x, y


def swipe_point(landmarks: Sequence[Landmark]) -> tuple[float, float]:
    """Blend fingertip and palm motion so an open-hand flick still registers."""
    fx, fy = two_finger_point(landmarks)
    px, py = palm_center(landmarks)
    return (fx + px) * 0.5, (fy + py) * 0.5


@dataclass
class ScrollResult:
    active: bool
    wheel: int = 0
    dy: float = 0.0


class TouchScrollController:
    """Turn a two-finger vertical slide into mouse-wheel deltas."""

    def __init__(self, *, dead_zone: float = 0.012, gain: float = 1800.0) -> None:
        self.dead_zone = float(dead_zone)
        self.gain = float(gain)
        self.reset()

    def reset(self) -> None:
        self._last_y: float | None = None
        self._smooth = 0.0
        self.active = False

    def update(self, landmarks: Sequence[Landmark] | None, *, enabled: bool) -> ScrollResult:
        if not enabled or landmarks is None or not two_finger_pose(landmarks):
            self.reset()
            return ScrollResult(active=False)
        _x, y = two_finger_point(landmarks)
        if self._last_y is None:
            self._last_y = y
            self.active = True
            return ScrollResult(active=True, wheel=0, dy=0.0)
        dy = y - self._last_y
        self._last_y = y
        if abs(dy) < self.dead_zone:
            return ScrollResult(active=True, wheel=0, dy=dy)
        # Camera y grows downward; wheel positive scrolls up, so invert.
        raw = -dy * self.gain
        self._smooth = self._smooth * 0.35 + raw * 0.65
        wheel = int(round(self._smooth))
        if wheel == 0:
            wheel = 1 if self._smooth > 0 else -1
        return ScrollResult(active=True, wheel=wheel, dy=dy)


@dataclass
class SwipeResult:
    summoned: bool = False
    dismissed: bool = False
    progress: float = 0.0


class SwipeDownSummon:
    """Quick downward flick summons AirMenu; an upward flick dismisses it."""

    def __init__(
        self,
        *,
        min_travel: float = 0.07,
        max_duration_s: float = 0.58,
        cooldown_s: float = 0.55,
        pose_grace_s: float = 0.12,
    ) -> None:
        self.min_travel = float(min_travel)
        self.max_duration_s = float(max_duration_s)
        self.cooldown_s = float(cooldown_s)
        self.pose_grace_s = float(pose_grace_s)
        self.reset()

    def reset(self) -> None:
        self._start_x: float | None = None
        self._start_y: float | None = None
        self._start_palm_y: float | None = None
        self._start_t: float | None = None
        self._lost_at: float | None = None
        self._cooldown_until = 0.0

    def update(self, timestamp: float, landmarks: Sequence[Landmark] | None) -> SwipeResult:
        timestamp = float(timestamp)
        pose_ok = landmarks is not None and swipe_pose(landmarks)
        if not pose_ok:
            if self._start_y is not None:
                if self._lost_at is None:
                    self._lost_at = timestamp
                if timestamp - self._lost_at <= self.pose_grace_s:
                    return SwipeResult(False, False, 0.0)
            self._start_x = None
            self._start_y = None
            self._start_palm_y = None
            self._start_t = None
            self._lost_at = None
            return SwipeResult(False, False, 0.0)
        self._lost_at = None
        assert landmarks is not None
        x, y = two_finger_point(landmarks)
        palm_y = palm_center(landmarks)[1]
        if self._start_y is None or self._start_t is None or self._start_x is None:
            self._start_x = x
            self._start_y = y
            self._start_palm_y = palm_y
            self._start_t = timestamp
            return SwipeResult(False, False, 0.0)
        finger_travel = y - self._start_y
        palm_travel = palm_y - (self._start_palm_y if self._start_palm_y is not None else palm_y)
        travel = finger_travel if abs(finger_travel) >= abs(palm_travel) else palm_travel
        drift = x - self._start_x
        elapsed = timestamp - self._start_t
        progress = max(0.0, min(1.0, abs(travel) / max(self.min_travel, 1e-6)))
        if timestamp < self._cooldown_until:
            return SwipeResult(False, False, progress)
        vertical = abs(travel) >= abs(drift) * 0.75
        if elapsed <= self.max_duration_s and travel >= self.min_travel and vertical:
            self._cooldown_until = timestamp + self.cooldown_s
            self._start_x = x
            self._start_y = y
            self._start_palm_y = palm_y
            self._start_t = timestamp
            return SwipeResult(True, False, 1.0)
        if elapsed <= self.max_duration_s and travel <= -self.min_travel and vertical:
            self._cooldown_until = timestamp + self.cooldown_s
            self._start_x = x
            self._start_y = y
            self._start_palm_y = palm_y
            self._start_t = timestamp
            return SwipeResult(False, True, 1.0)
        if elapsed > self.max_duration_s:
            self._start_x = x
            self._start_y = y
            self._start_palm_y = palm_y
            self._start_t = timestamp
        return SwipeResult(False, False, progress)


def gesture_readout(
    *,
    hand_present: bool,
    left_pinch: bool = False,
    right_pinch: bool = False,
    dragging: bool = False,
    scrolling: bool = False,
    swipe_summon: bool = False,
    swipe_dismiss: bool = False,
    swipe_flash: str | None = None,
) -> str:
    if swipe_flash:
        return swipe_flash
    if swipe_summon:
        return "Swipe Down -> Menu!"
    if swipe_dismiss:
        return "Swipe Up -> Hide"
    if scrolling:
        return "Scroll"
    if dragging:
        return "Drag"
    if left_pinch:
        return "Pinch"
    if right_pinch:
        return "Right Pinch"
    if hand_present:
        return "Tracking"
    return "Show your hand"


class MenuState:
    """Open / collapse state for the floating AirMenu."""

    PANELS = ("apps", "control", "displays", "actions", "camera", "calibration")

    def __init__(self) -> None:
        self.open = False
        self.panel = "apps"
        self.camera_visible = False

    def toggle(self) -> bool:
        self.open = not self.open
        if self.open:
            self.panel = "apps"
        return self.open

    def summon(self) -> None:
        self.open = True
        self.panel = "apps"

    def collapse(self) -> None:
        self.open = False

    def select(self, panel: str) -> None:
        if panel == "camera":
            self.camera_visible = not self.camera_visible
            self.panel = "camera"
            self.open = True
            return
        if panel == "close":
            self.collapse()
            return
        if panel in self.PANELS:
            self.panel = panel
            self.open = True
