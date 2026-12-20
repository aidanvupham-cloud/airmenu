"""Pinch gesture state machine for click, drag, double-click, and right-click."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Sequence

from hand_mouse.landmarks import (
    INDEX_TIP,
    MIDDLE_TIP,
    THUMB_TIP,
    Landmark,
    pinch_ratio,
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
    hold_to_drag_s: float = 0.18
    double_click_window_s: float = 0.40
    min_pinch_s: float = 0.035
    lost_hand_release_s: float = 0.10
    click_flash_s: float = 0.22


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
    approaching: bool = False


class GestureStateMachine:
    """Debounced pinch detector with drag hold, double-click, and safety release."""

    def __init__(self, config: GestureConfig | None = None) -> None:
        self.config = config or GestureConfig()
        self.reset()

    def reset(self) -> None:
        self._left_pinched = False
        self._right_pinched = False
        self._left_started: float | None = None
        self._right_started: float | None = None
        self._dragging = False
        self._left_down = False
        self._last_click_at: float | None = None
        self._hand_lost_at: float | None = None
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
            self._left_pinched = False
            self._right_pinched = False
            self._left_started = None
            self._right_started = None
            self._hand_lost_at = None
            return GestureResult(
                status=GestureStatus.PAUSED,
                events=events,
                hand_present=landmarks is not None,
            )

        self._paused = False
        hand_present = landmarks is not None and len(landmarks) >= 21

        if not hand_present:
            if self._hand_lost_at is None:
                self._hand_lost_at = timestamp
            lost_for = timestamp - self._hand_lost_at
            if lost_for >= self.config.lost_hand_release_s:
                events.extend(self._release_held())
                self._left_pinched = False
                self._right_pinched = False
                self._left_started = None
                self._right_started = None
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

        self._hand_lost_at = None
        assert landmarks is not None
        left_ratio = pinch_ratio(landmarks, THUMB_TIP, INDEX_TIP)
        right_ratio = pinch_ratio(landmarks, THUMB_TIP, MIDDLE_TIP)
        prefer_right = right_ratio + 0.02 < left_ratio
        approaching = (not prefer_right) and left_ratio < (self.config.pinch_on + 0.16)

        left_now = self._hysteresis(
            self._left_pinched,
            left_ratio,
            blocked=prefer_right and not self._left_pinched,
        )
        right_now = self._hysteresis(
            self._right_pinched,
            right_ratio,
            blocked=(not prefer_right and not self._right_pinched) or self._dragging,
        )

        if left_now and not self._left_pinched:
            self._left_started = timestamp
        if right_now and not self._right_pinched:
            self._right_started = timestamp

        # Left pinch hold becomes a drag after the hold threshold.
        if (
            left_now
            and self._left_started is not None
            and not self._dragging
            and (timestamp - self._left_started) >= self.config.hold_to_drag_s
        ):
            self._dragging = True
            self._left_down = True
            events.append(MouseEvent.LEFT_DOWN)

        if self._left_pinched and not left_now:
            events.extend(self._finish_left_pinch(timestamp))

        if self._right_pinched and not right_now:
            events.extend(self._finish_right_pinch(timestamp))

        self._left_pinched = left_now
        self._right_pinched = right_now

        if self._dragging:
            base = GestureStatus.DRAGGING
        elif self._right_pinched:
            base = GestureStatus.RIGHT_CLICK
        elif self._left_pinched:
            base = GestureStatus.LEFT_CLICK
        else:
            base = GestureStatus.TRACKING

        status = self._status_with_flash(timestamp, base)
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
            approaching=approaching or self._left_pinched,
        )

    def _hysteresis(self, currently_on: bool, ratio: float, *, blocked: bool) -> bool:
        if currently_on:
            return ratio < self.config.pinch_off
        if blocked:
            return False
        return ratio < self.config.pinch_on

    def _finish_left_pinch(self, timestamp: float) -> list[MouseEvent]:
        events: list[MouseEvent] = []
        started = self._left_started
        self._left_started = None
        held = 0.0 if started is None else timestamp - started

        if self._dragging or self._left_down:
            events.append(MouseEvent.LEFT_UP)
            self._dragging = False
            self._left_down = False
            return events

        if held < self.config.min_pinch_s:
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
        return events

    def _finish_right_pinch(self, timestamp: float) -> list[MouseEvent]:
        started = self._right_started
        self._right_started = None
        held = 0.0 if started is None else timestamp - started
        if held < self.config.min_pinch_s:
            return []
        self._flash(timestamp, GestureStatus.RIGHT_CLICK)
        return [MouseEvent.RIGHT_CLICK]

    def _release_held(self) -> list[MouseEvent]:
        events: list[MouseEvent] = []
        if self._left_down or self._dragging:
            events.append(MouseEvent.LEFT_UP)
        if self._left_down or self._dragging or self._left_pinched or self._right_pinched:
            events.append(MouseEvent.RELEASE_ALL)
        self._dragging = False
        self._left_down = False
        return events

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
