"""Low-latency cursor smoothing: One Euro Filter plus a dead zone."""

from __future__ import annotations

from math import hypot, pi


def _alpha(cutoff: float, dt: float) -> float:
    cutoff = max(float(cutoff), 1e-6)
    dt = max(float(dt), 1e-6)
    tau = 1.0 / (2.0 * pi * cutoff)
    return 1.0 / (1.0 + tau / dt)


class LowPassFilter:
    def __init__(self) -> None:
        self._initialized = False
        self._hat = 0.0

    @property
    def value(self) -> float | None:
        return self._hat if self._initialized else None

    def reset(self) -> None:
        self._initialized = False
        self._hat = 0.0

    def filter(self, value: float, alpha: float) -> float:
        if not self._initialized:
            self._hat = float(value)
            self._initialized = True
        else:
            alpha = min(max(float(alpha), 0.0), 1.0)
            self._hat = alpha * float(value) + (1.0 - alpha) * self._hat
        return self._hat


class OneEuroFilter:
    """Casiez One Euro Filter — steady when still, responsive when moving."""

    def __init__(
        self,
        min_cutoff: float = 1.0,
        beta: float = 0.007,
        d_cutoff: float = 1.0,
    ) -> None:
        self.min_cutoff = float(min_cutoff)
        self.beta = float(beta)
        self.d_cutoff = float(d_cutoff)
        self._x = LowPassFilter()
        self._dx = LowPassFilter()
        self._last_time: float | None = None
        self._last_value: float | None = None

    def reset(self) -> None:
        self._x.reset()
        self._dx.reset()
        self._last_time = None
        self._last_value = None

    def configure(self, min_cutoff: float, beta: float, d_cutoff: float = 1.0) -> None:
        self.min_cutoff = float(min_cutoff)
        self.beta = float(beta)
        self.d_cutoff = float(d_cutoff)

    def filter(self, value: float, timestamp: float) -> float:
        value = float(value)
        timestamp = float(timestamp)
        if self._last_time is None or self._last_value is None:
            self._last_time = timestamp
            self._last_value = value
            self._x.filter(value, 1.0)
            self._dx.filter(0.0, 1.0)
            return value

        dt = timestamp - self._last_time
        if dt <= 1e-6:
            dt = 1e-6
        self._last_time = timestamp

        dx = (value - self._last_value) / dt
        self._last_value = value
        edx = self._dx.filter(dx, _alpha(self.d_cutoff, dt))
        cutoff = self.min_cutoff + self.beta * abs(edx)
        return self._x.filter(value, _alpha(cutoff, dt))


def smoothing_params(amount: float) -> tuple[float, float]:
    """Map a 0..1 smoothing slider to One Euro min_cutoff and beta.

    Higher smoothing lowers the cutoff (steadier hover) and reduces beta
    so fast motion still tracks without lag spikes.
    """
    amount = min(max(float(amount), 0.0), 1.0)
    min_cutoff = 3.6 - amount * 3.0  # 3.6 .. 0.6
    beta = 0.85 - amount * 0.78  # 0.85 .. 0.07
    return min_cutoff, beta


class CursorSmoother:
    """Filter screen-space cursor coordinates and apply a pixel dead zone."""

    def __init__(self, smoothing: float = 0.55, dead_zone_px: float = 6.0) -> None:
        self._fx = OneEuroFilter()
        self._fy = OneEuroFilter()
        self._last: tuple[float, float] | None = None
        self.dead_zone_px = float(dead_zone_px)
        self.set_smoothing(smoothing)

    def set_smoothing(self, amount: float) -> None:
        min_cutoff, beta = smoothing_params(amount)
        self._fx.configure(min_cutoff, beta)
        self._fy.configure(min_cutoff, beta)

    def set_dead_zone(self, pixels: float) -> None:
        self.dead_zone_px = max(float(pixels), 0.0)

    def reset(self) -> None:
        self._fx.reset()
        self._fy.reset()
        self._last = None

    def update(self, x: float, y: float, timestamp: float) -> tuple[float, float]:
        sx = self._fx.filter(x, timestamp)
        sy = self._fy.filter(y, timestamp)
        if self._last is None:
            self._last = (sx, sy)
            return sx, sy

        if hypot(sx - self._last[0], sy - self._last[1]) < self.dead_zone_px:
            return self._last

        self._last = (sx, sy)
        return sx, sy
