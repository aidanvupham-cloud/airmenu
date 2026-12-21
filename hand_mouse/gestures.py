"""Pinch gesture state machine for click, drag, double-click, and right-click."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Sequence

from hand_mouse.landmarks import (
    INDEX_TIP,
    MIDDLE_TIP,
    RING_TIP,
    THUMB_TIP,
    Landmark,
    hand_ready_for_click,
    pinch_ratio,
    pointing_pose,
)


class GestureStatus(str, Enum):
    PAUSED = "Paused"
    NO_HAND = "No Hand"
    TRACKING = "Tracking"
    LEFT_CLICK = "Left Click"
    DOUBLE_CLICK = "Double Click"
    DRAGGING = "Dragging"
    RIGHT_CLICK = "Right Click"


class MouseEvent(str, Enum):
    LEFT_DOWN = "left_down"
    LEFT_UP = "left_up"
    LEFT_CLICK = "left_click"
    DOUBLE_CLICK = "double_click"
    RIGHT_CLICK = "right_click"
    RELEASE_ALL = "release_all"


@dataclass
class GestureConfig:
    pinch_on: float = 0.36
    pinch_off: float = 0.50
    hold_to_drag_s: float = 0.12
    double_click_window_s: float = 0.40
    min_pinch_s: float = 0.050
    min_pinch_frames: int = 2
    lost_hand_release_s: float = 0.10
    click_flash_s: float = 0.22
    grace_s: float = 0.12
    right_pinch_scale: float = 0.92
    refractory_s: float = 0.08

    def right_pinch_on(self) -> float:
        return self.pinch_on * self.right_pinch_scale

    def right_pinch_off(self) -> float:
        return max(self.right_pinch_on() * 1.32, self.pinch_off * 0.86)

    def drag_pinch_on(self) -> float:
        return self.pinch_on

    def drag_pinch_off(self) -> float:
        return self.pinch_off


def pinch_thresholds(sensitivity: float) -> tuple[float, float]:
    """Higher sensitivity makes a pinch easier (larger distance still counts)."""
    sensitivity = min(max(float(sensitivity), 0.0), 1.0)
    pinch_on = 0.26 + sensitivity * 0.22  # 0.26 .. 0.48
    pinch_off = pinch_on * 1.38
    return pinch_on, pinch_off


@dataclass
class GestureResult:
    status: GestureStatus
    events: list[MouseEvent] = field(default_factory=list)
    left_pinch: bool = False
    right_pinch: bool = False
    dragging: bool = False
    cursor_frozen: bool = False
    hand_present: bool = False
    left_ratio: float = 1.0
    right_ratio: float = 1.0
    drag_ratio: float = 1.0
    approaching: bool = False
    pointing: bool = False
    cursor_can_move: bool = False


class GestureStateMachine:
    """Debounced pinch detector: index click, middle drag, ring right-click."""

    def __init__(self, config: GestureConfig | None = None) -> None:
        self.config = config or GestureConfig()
        self.reset()

    def reset(self) -> None:
        self._left_pinched = False
        self._right_pinched = False
        self._drag_pinched = False
        self._left_started: float | None = None
        self._right_started: float | None = None
        self._drag_started: float | None = None
        self._left_frames = 0
        self._right_frames = 0
        self._drag_frames = 0
        self._dragging = False
        self._left_down = False
        self._last_click_at: float | None = None
        self._hand_lost_at: float | None = None
        self._hand_acquired_at: float | None = None
        self._pinch_armed = False
        self._flash_until = 0.0
        self._flash_status = GestureStatus.TRACKING
        self._paused = False

    def configure(self, config: GestureConfig) -> None:
        self.config = config

    def update(
        self,
        timestamp: float,
        landmarks: Sequence[Landmark] | None,
        *,
        paused: bool,
    ) -> GestureResult:
        timestamp = float(timestamp)
        events: list[MouseEvent] = []

        if paused:
            events.extend(self._release_held())
            self._paused = True
            self._clear_pinch_state()
            self._hand_lost_at = None
            self._hand_acquired_at = None
            self._pinch_armed = False
            pointing = pointing_pose(landmarks)
            return GestureResult(
                status=GestureStatus.PAUSED,
                events=events,
                hand_present=landmarks is not None,
                pointing=pointing,
            )

        self._paused = False
        hand_present = landmarks is not None and len(landmarks) >= 21

        if not hand_present:
            if self._hand_lost_at is None:
                self._hand_lost_at = timestamp
            lost_for = timestamp - self._hand_lost_at
            if lost_for >= self.config.lost_hand_release_s:
                events.extend(self._release_held())
                self._clear_pinch_state()
                self._hand_acquired_at = None
                self._pinch_armed = False
            status = self._status_with_flash(timestamp, GestureStatus.NO_HAND)
            return GestureResult(
                status=status,
                events=events,
                left_pinch=self._left_pinched,
                right_pinch=self._right_pinched,
                dragging=self._dragging,
                cursor_frozen=self._left_pinched or self._right_pinched,
                hand_present=False,
            )

        if self._hand_acquired_at is None or self._hand_lost_at is not None:
            self._hand_acquired_at = timestamp
            self._pinch_armed = False
        self._hand_lost_at = None
        assert landmarks is not None
        left_ratio = pinch_ratio(landmarks, THUMB_TIP, INDEX_TIP)
        drag_ratio = pinch_ratio(landmarks, THUMB_TIP, MIDDLE_TIP)
        right_ratio = pinch_ratio(landmarks, THUMB_TIP, RING_TIP)
        pointing = pointing_pose(landmarks)
        closest = min(left_ratio, drag_ratio, right_ratio)
        prefer_left = left_ratio <= closest + 0.02
        prefer_drag = (not prefer_left) and drag_ratio <= right_ratio + 0.02
        prefer_right = (not prefer_left) and (not prefer_drag)
        approaching = prefer_left and left_ratio < (self.config.pinch_on + 0.16)

        settled = (timestamp - self._hand_acquired_at) >= self.config.grace_s
        pose_ok = hand_ready_for_click(landmarks)
        open_pose = (
            left_ratio >= self.config.pinch_off
            and drag_ratio >= self.config.drag_pinch_off()
            and right_ratio >= self.config.right_pinch_off()
        )
        if settled and pose_ok and open_pose:
            self._pinch_armed = True

        can_pinch = settled and pose_ok and self._pinch_armed
        if not pose_ok:
            if self._left_pinched or self._right_pinched or self._dragging or self._left_down or self._drag_pinched:
                events.extend(self._abort_pinch())
            else:
                self._clear_pinch_state()
                self._pinch_armed = False
            status = self._status_with_flash(timestamp, GestureStatus.TRACKING)
            return GestureResult(
                status=status,
                events=events,
                hand_present=True,
                left_ratio=left_ratio,
                right_ratio=right_ratio,
                drag_ratio=drag_ratio,
                approaching=False,
                pointing=pointing,
                cursor_can_move=False,
            )

        left_now = False
        drag_now = False
        right_now = False
        if can_pinch:
            left_now = self._hysteresis(
                self._left_pinched or self._left_frames > 0,
                left_ratio,
                on=self.config.pinch_on,
                off=self.config.pinch_off,
                blocked=(not prefer_left) and not self._left_pinched,
            )
            drag_now = self._hysteresis(
                self._drag_pinched or self._drag_frames > 0 or self._dragging,
                drag_ratio,
                on=self.config.drag_pinch_on(),
                off=self.config.drag_pinch_off(),
                blocked=((not prefer_drag) and not self._drag_pinched and not self._dragging) or self._left_pinched,
            )
            right_now = self._hysteresis(
                self._right_pinched or self._right_frames > 0,
                right_ratio,
                on=self.config.right_pinch_on(),
                off=self.config.right_pinch_off(),
                blocked=((not prefer_right) and not self._right_pinched) or self._dragging or self._left_pinched,
            )
        elif self._dragging or self._left_down:
            drag_now = (self._drag_pinched or self._dragging) and drag_ratio < self.config.drag_pinch_off()

        if left_now:
            if self._left_frames == 0:
                self._left_started = timestamp
            self._left_frames += 1
        else:
            if self._left_pinched:
                events.extend(self._finish_left_pinch(timestamp))
            self._left_frames = 0
            if not self._left_pinched:
                self._left_started = None

        if drag_now:
            if self._drag_frames == 0:
                self._drag_started = timestamp
            self._drag_frames += 1
        else:
            if self._drag_pinched or self._dragging or self._left_down:
                events.extend(self._finish_drag_pinch(timestamp))
            self._drag_frames = 0
            if not self._drag_pinched:
                self._drag_started = None

        if right_now:
            if self._right_frames == 0:
                self._right_started = timestamp
            self._right_frames += 1
        else:
            if self._right_pinched:
                events.extend(self._finish_right_pinch(timestamp))
            self._right_frames = 0
            if not self._right_pinched:
                self._right_started = None

        left_confirmed = left_now and self._pinch_confirmed(
            self._left_started, self._left_frames, timestamp
        )
        drag_confirmed = drag_now and self._pinch_confirmed(
            self._drag_started, self._drag_frames, timestamp
        )
        right_confirmed = right_now and self._pinch_confirmed(
            self._right_started, self._right_frames, timestamp
        )

        if drag_confirmed and not self._dragging:
            self._dragging = True
            self._left_down = True
            events.append(MouseEvent.LEFT_DOWN)

        self._left_pinched = left_confirmed
        self._drag_pinched = drag_confirmed
        self._right_pinched = right_confirmed

        if self._dragging:
            base = GestureStatus.DRAGGING
        elif self._right_pinched:
            base = GestureStatus.RIGHT_CLICK
        elif self._left_pinched:
            base = GestureStatus.LEFT_CLICK
        else:
            base = GestureStatus.TRACKING

        status = self._status_with_flash(timestamp, base)
        cursor_can_move = bool(pointing or self._dragging)
        return GestureResult(
            status=status,
            events=events,
            left_pinch=self._left_pinched,
            right_pinch=self._right_pinched,
            dragging=self._dragging,
            cursor_frozen=self._left_pinched and not self._dragging,
            hand_present=True,
            left_ratio=left_ratio,
            right_ratio=right_ratio,
            drag_ratio=drag_ratio,
            approaching=approaching or self._left_pinched,
            pointing=pointing,
            cursor_can_move=cursor_can_move,
        )

    def _pinch_confirmed(self, started: float | None, frames: int, timestamp: float) -> bool:
        if started is None:
            return False
        if frames < max(int(self.config.min_pinch_frames), 1):
            return False
        return (timestamp - started) >= self.config.min_pinch_s

    def _hysteresis(
        self,
        currently_on: bool,
        ratio: float,
        *,
        on: float,
        off: float,
        blocked: bool,
    ) -> bool:
        if currently_on:
            return ratio < off
        if blocked:
            return False
        return ratio < on

    def _finish_left_pinch(self, timestamp: float) -> list[MouseEvent]:
        events: list[MouseEvent] = []
        started = self._left_started
        self._left_started = None
        held = 0.0 if started is None else timestamp - started
        confirmed = self._left_pinched

        if not confirmed or held < self.config.min_pinch_s:
            return events
        if self._in_refractory(timestamp):
            return events

        if (
            self._last_click_at is not None
            and (timestamp - self._last_click_at) <= self.config.double_click_window_s
        ):
            events.append(MouseEvent.LEFT_CLICK)
            events.append(MouseEvent.DOUBLE_CLICK)
            self._last_click_at = None
            self._flash(timestamp, GestureStatus.DOUBLE_CLICK)
        else:
            events.append(MouseEvent.LEFT_CLICK)
            self._last_click_at = timestamp
            self._flash(timestamp, GestureStatus.LEFT_CLICK)
        self._pinch_armed = True
        return events

    def _finish_drag_pinch(self, timestamp: float) -> list[MouseEvent]:
        events: list[MouseEvent] = []
        self._drag_started = None
        if self._left_down or self._dragging:
            events.append(MouseEvent.LEFT_UP)
        self._dragging = False
        self._left_down = False
        self._drag_pinched = False
        self._pinch_armed = True
        _ = timestamp
        return events

    def _finish_right_pinch(self, timestamp: float) -> list[MouseEvent]:
        started = self._right_started
        self._right_started = None
        held = 0.0 if started is None else timestamp - started
        if not self._right_pinched or held < self.config.min_pinch_s:
            return []
        if self._in_refractory(timestamp):
            return []
        self._flash(timestamp, GestureStatus.RIGHT_CLICK)
        self._last_click_at = timestamp
        self._pinch_armed = True
        return [MouseEvent.RIGHT_CLICK]

    def _in_refractory(self, timestamp: float) -> bool:
        if self._last_click_at is None:
            return False
        return (timestamp - self._last_click_at) < self.config.refractory_s

    def _abort_pinch(self) -> list[MouseEvent]:
        events: list[MouseEvent] = []
        if self._left_down or self._dragging:
            events.append(MouseEvent.LEFT_UP)
            events.append(MouseEvent.RELEASE_ALL)
        self._dragging = False
        self._left_down = False
        self._clear_pinch_state()
        self._pinch_armed = False
        return events

    def _release_held(self) -> list[MouseEvent]:
        events: list[MouseEvent] = []
        if self._left_down or self._dragging:
            events.append(MouseEvent.LEFT_UP)
        if self._left_down or self._dragging or self._left_pinched or self._right_pinched or self._drag_pinched:
            events.append(MouseEvent.RELEASE_ALL)
        self._dragging = False
        self._left_down = False
        return events

    def _clear_pinch_state(self) -> None:
        self._left_pinched = False
        self._right_pinched = False
        self._drag_pinched = False
        self._left_started = None
        self._right_started = None
        self._drag_started = None
        self._left_frames = 0
        self._right_frames = 0
        self._drag_frames = 0

    def _flash(self, timestamp: float, status: GestureStatus) -> None:
        self._flash_until = timestamp + self.config.click_flash_s
        self._flash_status = status

    def _status_with_flash(self, timestamp: float, base: GestureStatus) -> GestureStatus:
        if timestamp <= self._flash_until and base in {
            GestureStatus.TRACKING,
            GestureStatus.NO_HAND,
        }:
            return self._flash_status
        return base
