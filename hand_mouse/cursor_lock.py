"""Pre-pinch approach freeze so the final squeeze cannot drag the cursor."""

from __future__ import annotations

from dataclasses import dataclass
from math import hypot


def approach_threshold(pinch_on: float) -> float:
    """Wider than the click trigger so lock engages before the fingers close."""
    return float(pinch_on) + 0.16


@dataclass
class PinchLockResult:
    x: float
    y: float
    locked: bool
    approaching: bool


class PinchLock:
    """Freeze the cursor as a pinch approaches; unlock on release or drag travel."""

    def __init__(self, drag_radius_px: float = 26.0) -> None:
        self.drag_radius_px = float(drag_radius_px)
        self.reset()

    def reset(self) -> None:
        self.locked = False
        self._lock_x = 0.0
        self._lock_y = 0.0
        self._drag_origin: tuple[float, float] | None = None

    def update(
        self,
        x: float,
        y: float,
        *,
        enabled: bool,
        approaching: bool,
        pinching: bool,
        dragging: bool,
    ) -> PinchLockResult:
        x = float(x)
        y = float(y)
        hold = bool(enabled) and (approaching or pinching)

        if not hold:
            self.locked = False
            self._drag_origin = None
            return PinchLockResult(x=x, y=y, locked=False, approaching=False)

        if not self.locked:
            self.locked = True
            self._lock_x = x
            self._lock_y = y
            self._drag_origin = (x, y)

        if dragging and self._drag_origin is not None:
            traveled = hypot(x - self._drag_origin[0], y - self._drag_origin[1])
            if traveled >= self.drag_radius_px:
                self.locked = False
                self._drag_origin = None
                return PinchLockResult(x=x, y=y, locked=False, approaching=approaching)

        return PinchLockResult(
            x=self._lock_x,
            y=self._lock_y,
            locked=True,
            approaching=approaching and not pinching,
        )
