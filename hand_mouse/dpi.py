"""Enable per-monitor DPI awareness before Tk or Win32 screen queries."""

from __future__ import annotations

import sys

_ENABLED = False
_MODE = "unavailable"


def dpi_mode() -> str:
    return _MODE


def enable_dpi_awareness() -> str:
    """Opt into physical-pixel coordinates on Windows.

    Must run before Tkinter starts and before any GetSystemMetrics /
    EnumDisplayMonitors call. Otherwise Windows reports DPI-virtualized
    sizes and the cursor cannot cover the real desktop or Monitor 2.
    """
    global _ENABLED, _MODE
    if _ENABLED:
        return _MODE
    _ENABLED = True
    if sys.platform != "win32":
        _MODE = "not-windows"
        return _MODE

    import ctypes

    from hand_mouse.win32 import configure_win32

    configure_win32()
    user32 = ctypes.windll.user32
    # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 == -4, passed as a pointer-sized HANDLE.
    try:
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            _MODE = "per-monitor-v2"
            return _MODE
    except Exception:
        pass
    try:
        # PROCESS_PER_MONITOR_DPI_AWARE == 2
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        _MODE = "per-monitor"
        return _MODE
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
        _MODE = "system"
        return _MODE
    except Exception:
        _MODE = "failed"
        return _MODE
