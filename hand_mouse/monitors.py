"""Multi-monitor geometry, virtual-desktop mapping, and edge-jump control."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field


MONITOR_EDGE_JUMP = "edge_jump"
MONITOR_SPAN = "span"
MONITOR_LOCK = "lock"
MONITOR_MODES = (MONITOR_EDGE_JUMP, MONITOR_SPAN, MONITOR_LOCK)

EDGE_CHARGE_S = 0.30
EDGE_COOLDOWN_S = 0.45
EDGE_BAND = 0.045
EDGE_INSET = 0.04


@dataclass(frozen=True)
class Monitor:
    index: int
    x: int
    y: int
    width: int
    height: int
    primary: bool = False
    name: str = ""

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    @property
    def label(self) -> str:
        return self.name or f"MON {self.index}"

    def contains(self, x: int, y: int) -> bool:
        return self.x <= x < self.right and self.y <= y < self.bottom


@dataclass
class VirtualDesktop:
    x: int
    y: int
    width: int
    height: int
    monitors: list[Monitor] = field(default_factory=list)

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    def monitor_by_index(self, index: int) -> Monitor:
        for monitor in self.monitors:
            if monitor.index == index:
                return monitor
        return self.primary_monitor()

    def primary_monitor(self) -> Monitor:
        for monitor in self.monitors:
            if monitor.primary:
                return monitor
        if self.monitors:
            return self.monitors[0]
        return Monitor(1, self.x, self.y, max(self.width, 1), max(self.height, 1), True, "MON 1")

    def monitor_at(self, x: int, y: int) -> Monitor:
        for monitor in self.monitors:
            if monitor.contains(x, y):
                return monitor
        return self.primary_monitor()


def demo_virtual_desktop() -> VirtualDesktop:
    """Simulated dual-monitor layout with a left display at negative X."""
    left = Monitor(1, -1920, 0, 1920, 1080, False, "MON 1")
    primary = Monitor(2, 0, 0, 1920, 1080, True, "MON 2")
    return VirtualDesktop(x=-1920, y=0, width=3840, height=1080, monitors=[left, primary])


def fallback_virtual_desktop() -> VirtualDesktop:
    monitor = Monitor(1, 0, 0, 1920, 1080, True, "MON 1")
    return VirtualDesktop(x=0, y=0, width=1920, height=1080, monitors=[monitor])


def detect_virtual_desktop(*, demo: bool = False) -> VirtualDesktop:
    if demo or sys.platform != "win32":
        return demo_virtual_desktop() if demo else _linux_or_fallback()
    try:
        return _detect_windows_desktop()
    except Exception:
        return fallback_virtual_desktop()


def _linux_or_fallback() -> VirtualDesktop:
    # Demo and unit tests use the dual-monitor mock; a plain Linux session
    # still gets a safe single-display fallback unless demo mode is on.
    return fallback_virtual_desktop()


def _detect_windows_desktop() -> VirtualDesktop:
    import ctypes
    from ctypes import wintypes

    from hand_mouse.dpi import enable_dpi_awareness

    enable_dpi_awareness()
    user32 = ctypes.windll.user32

    monitors: list[Monitor] = []

    MonitorEnumProc = ctypes.WINFUNCTYPE(
        ctypes.c_int,
        wintypes.HMONITOR,
        wintypes.HDC,
        ctypes.POINTER(wintypes.RECT),
        wintypes.LPARAM,
    )

    def _callback(hmonitor, _hdc, _rect, _lparam):
        class MONITORINFO(ctypes.Structure):
            _fields_ = (
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
            )

        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
            rect = info.rcMonitor
            monitors.append(
                Monitor(
                    index=0,
                    x=int(rect.left),
                    y=int(rect.top),
                    width=max(int(rect.right - rect.left), 1),
                    height=max(int(rect.bottom - rect.top), 1),
                    primary=bool(info.dwFlags & 1),
                )
            )
        return 1

    callback = MonitorEnumProc(_callback)
    user32.EnumDisplayMonitors(0, 0, callback, 0)
    if not monitors:
        raise RuntimeError("EnumDisplayMonitors returned no displays")

    monitors.sort(key=lambda item: (item.x, item.y))
    numbered = [
        Monitor(
            index=i + 1,
            x=monitor.x,
            y=monitor.y,
            width=monitor.width,
            height=monitor.height,
            primary=monitor.primary,
            name=f"MON {i + 1}",
        )
        for i, monitor in enumerate(monitors)
    ]
    vx = int(user32.GetSystemMetrics(76))
    vy = int(user32.GetSystemMetrics(77))
    vw = max(int(user32.GetSystemMetrics(78)), 1)
    vh = max(int(user32.GetSystemMetrics(79)), 1)
    return VirtualDesktop(x=vx, y=vy, width=vw, height=vh, monitors=numbered)


def normalize_virtual(x: int, y: int, desktop: VirtualDesktop) -> tuple[int, int]:
    """Convert virtual-desktop pixels to SendInput 0..65535 absolute coords."""
    width = max(desktop.width - 1, 1)
    height = max(desktop.height - 1, 1)
    nx = (int(x) - desktop.x) / width
    ny = (int(y) - desktop.y) / height
    nx = 0.0 if nx < 0.0 else 1.0 if nx > 1.0 else nx
    ny = 0.0 if ny < 0.0 else 1.0 if ny > 1.0 else ny
    return int(round(nx * 65535)), int(round(ny * 65535))


def map_unit_to_rect(ux: float, uy: float, monitor: Monitor) -> tuple[int, int]:
    ux = 0.0 if ux < 0.0 else 1.0 if ux > 1.0 else ux
    uy = 0.0 if uy < 0.0 else 1.0 if uy > 1.0 else uy
    px = monitor.x + int(round(ux * max(monitor.width - 1, 0)))
    py = monitor.y + int(round(uy * max(monitor.height - 1, 0)))
    return px, py


def map_unit_to_desktop(ux: float, uy: float, desktop: VirtualDesktop) -> tuple[int, int]:
    ux = 0.0 if ux < 0.0 else 1.0 if ux > 1.0 else ux
    uy = 0.0 if uy < 0.0 else 1.0 if uy > 1.0 else uy
    px = desktop.x + int(round(ux * max(desktop.width - 1, 0)))
    py = desktop.y + int(round(uy * max(desktop.height - 1, 0)))
    return px, py


def find_neighbor(monitor: Monitor, direction: str, monitors: list[Monitor]) -> Monitor | None:
    """Return the adjacent display in ``left/right/up/down``, if one exists."""
    best: Monitor | None = None
    best_gap: int | None = None
    for other in monitors:
        if other.index == monitor.index:
            continue
        if direction == "left":
            gap = monitor.x - other.right
            overlap = min(monitor.bottom, other.bottom) - max(monitor.y, other.y)
            aligned = overlap > min(monitor.height, other.height) * 0.25
        elif direction == "right":
            gap = other.x - monitor.right
            overlap = min(monitor.bottom, other.bottom) - max(monitor.y, other.y)
            aligned = overlap > min(monitor.height, other.height) * 0.25
        elif direction == "up":
            gap = monitor.y - other.bottom
            overlap = min(monitor.right, other.right) - max(monitor.x, other.x)
            aligned = overlap > min(monitor.width, other.width) * 0.25
        elif direction == "down":
            gap = other.y - monitor.bottom
            overlap = min(monitor.right, other.right) - max(monitor.x, other.x)
            aligned = overlap > min(monitor.width, other.width) * 0.25
        else:
            return None
        if not aligned:
            continue
        # Allow a seam or a modest layout gap; reject displays that sit far away.
        if gap < -40 or gap > 240:
            continue
        if best_gap is None or abs(gap) < abs(best_gap):
            best = other
            best_gap = gap
    return best


def edge_direction(ux: float, uy: float, band: float = EDGE_BAND) -> str | None:
    if ux <= band:
        return "left"
    if ux >= 1.0 - band:
        return "right"
    if uy <= band:
        return "up"
    if uy >= 1.0 - band:
        return "down"
    return None


def entry_point(monitor: Monitor, from_direction: str, ux: float, uy: float) -> tuple[int, int]:
    """Land just inside the edge opposite the jump direction."""
    if from_direction == "right":
        return map_unit_to_rect(EDGE_INSET, uy, monitor)
    if from_direction == "left":
        return map_unit_to_rect(1.0 - EDGE_INSET, uy, monitor)
    if from_direction == "down":
        return map_unit_to_rect(ux, EDGE_INSET, monitor)
    if from_direction == "up":
        return map_unit_to_rect(ux, 1.0 - EDGE_INSET, monitor)
    return map_unit_to_rect(ux, uy, monitor)


@dataclass
class EdgeJumpState:
    monitor_index: int
    charge: float = 0.0
    direction: str | None = None
    jumped: bool = False
    cursor: tuple[int, int] | None = None


class EdgeJumpController:
    def __init__(
        self,
        *,
        charge_s: float = EDGE_CHARGE_S,
        cooldown_s: float = EDGE_COOLDOWN_S,
        band: float = EDGE_BAND,
    ) -> None:
        self.charge_s = float(charge_s)
        self.cooldown_s = float(cooldown_s)
        self.band = float(band)
        self.monitor_index = 1
        self._charge = 0.0
        self._direction: str | None = None
        self._last_time: float | None = None
        self._cooldown_until = 0.0

    def set_monitor(self, index: int) -> None:
        self.monitor_index = int(index)
        self._charge = 0.0
        self._direction = None

    def cycle(self, desktop: VirtualDesktop) -> int:
        indexes = [monitor.index for monitor in desktop.monitors] or [1]
        if self.monitor_index not in indexes:
            self.monitor_index = indexes[0]
        else:
            pos = indexes.index(self.monitor_index)
            self.monitor_index = indexes[(pos + 1) % len(indexes)]
        self._charge = 0.0
        self._direction = None
        return self.monitor_index

    def update(
        self,
        timestamp: float,
        ux: float,
        uy: float,
        desktop: VirtualDesktop,
        *,
        enabled: bool,
    ) -> EdgeJumpState:
        timestamp = float(timestamp)
        dt = 0.0 if self._last_time is None else max(timestamp - self._last_time, 0.0)
        self._last_time = timestamp
        monitor = desktop.monitor_by_index(self.monitor_index)
        self.monitor_index = monitor.index
        cursor = map_unit_to_rect(ux, uy, monitor)

        if not enabled or timestamp < self._cooldown_until:
            self._charge = 0.0
            self._direction = None
            return EdgeJumpState(self.monitor_index, 0.0, None, False, cursor)

        direction = edge_direction(ux, uy, self.band)
        neighbor = find_neighbor(monitor, direction, desktop.monitors) if direction else None
        if neighbor is None:
            self._charge = 0.0
            self._direction = None
            return EdgeJumpState(self.monitor_index, 0.0, None, False, cursor)

        if direction != self._direction:
            self._direction = direction
            self._charge = 0.0
        self._charge = min(1.0, self._charge + (dt / max(self.charge_s, 1e-3)))
        if self._charge < 1.0:
            return EdgeJumpState(self.monitor_index, self._charge, direction, False, cursor)

        landed = entry_point(neighbor, direction, ux, uy)
        self.monitor_index = neighbor.index
        self._charge = 0.0
        self._direction = None
        self._cooldown_until = timestamp + self.cooldown_s
        return EdgeJumpState(self.monitor_index, 0.0, direction, True, landed)


def default_monitor_mode(desktop: VirtualDesktop, stored: str | None = None) -> str:
    if stored in MONITOR_MODES:
        return stored
    return MONITOR_EDGE_JUMP if len(desktop.monitors) >= 2 else MONITOR_LOCK


def monitor_center(monitor: Monitor) -> tuple[int, int]:
    return monitor.x + monitor.width // 2, monitor.y + monitor.height // 2


def describe_displays(desktop: VirtualDesktop) -> list[str]:
    lines = []
    for monitor in desktop.monitors:
        primary = " primary" if monitor.primary else ""
        lines.append(
            f"{monitor.label}: {monitor.width}x{monitor.height} @ ({monitor.x}, {monitor.y}){primary}"
        )
    lines.append(
        f"Virtual desktop: {desktop.width}x{desktop.height} @ ({desktop.x}, {desktop.y})"
    )
    return lines
