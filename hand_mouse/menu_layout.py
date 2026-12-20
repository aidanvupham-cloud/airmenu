"""Placement helpers so the floating AirMenu stays on the active monitor."""

from __future__ import annotations

import sys

from hand_mouse.monitors import Monitor, VirtualDesktop
from hand_mouse.touch import MenuState


RAIL_W = 72
PANEL_W = 292
RAIL_GAP = 16
MENU_H = 628
MENU_W = RAIL_W + RAIL_GAP + PANEL_W
MENU_MARGIN = 20
OVERLAY_ALPHA = 0.90
TRANSPARENT_COLOR = "#010203"
CAMERA_MINI_W = 300
CAMERA_MINI_H = 210
CAMERA_MINI_MARGIN = 16


def initial_menu_state(
    *,
    demo: bool = False,
    screenshot: bool = False,
    show_camera_on_start: bool = True,
) -> MenuState:
    """Demo / screenshot starts with the Apps menu open. Screenshots hide the camera."""
    menu = MenuState()
    menu.camera_visible = bool(show_camera_on_start) and not screenshot
    if demo or screenshot:
        menu.summon()
    else:
        menu.collapse()
    return menu


def place_camera_mini(
    monitor: Monitor,
    *,
    width: int = CAMERA_MINI_W,
    height: int = CAMERA_MINI_H,
    margin: int = CAMERA_MINI_MARGIN,
) -> tuple[int, int]:
    """Dock the compact hand-view in the bottom-right corner of a monitor."""
    x = monitor.right - int(width) - int(margin)
    y = monitor.bottom - int(height) - int(margin)
    if x < monitor.x:
        x = monitor.x
    if y < monitor.y:
        y = monitor.y
    return int(x), int(y)


def placement_desktop(
    desktop: VirtualDesktop,
    *,
    demo: bool,
    screen_w: int,
    screen_h: int,
) -> VirtualDesktop:
    """Demo and non-Windows hosts place the menu on the visible screen."""
    if demo or sys.platform != "win32":
        monitor = Monitor(1, 0, 0, max(int(screen_w), 1), max(int(screen_h), 1), True, "SCREEN")
        return VirtualDesktop(0, 0, monitor.width, monitor.height, [monitor])
    return desktop


def monitor_for_point(desktop: VirtualDesktop, point: tuple[int, int] | None) -> Monitor:
    if point is None:
        return desktop.primary_monitor()
    return desktop.monitor_at(int(point[0]), int(point[1]))


def clamp_menu_origin(
    monitor: Monitor,
    menu_w: int,
    menu_h: int,
    x: float,
    y: float,
    *,
    margin: int = MENU_MARGIN,
) -> tuple[int, int]:
    min_x = monitor.x + margin
    min_y = monitor.y + margin
    max_x = monitor.right - menu_w - margin
    max_y = monitor.bottom - menu_h - margin
    if max_x < min_x:
        placed_x = monitor.x
    else:
        placed_x = min(max(int(round(x)), min_x), max_x)
    if max_y < min_y:
        placed_y = monitor.y
    else:
        placed_y = min(max(int(round(y)), min_y), max_y)
    return placed_x, placed_y


def place_menu(
    monitor: Monitor,
    *,
    cursor: tuple[int, int] | None = None,
    menu_w: int = MENU_W,
    menu_h: int = MENU_H,
    margin: int = MENU_MARGIN,
) -> tuple[int, int]:
    """Place the menu near the cursor, fully inside the active monitor."""
    if cursor is None:
        x = monitor.right - menu_w - margin
        y = monitor.y + max((monitor.height - menu_h) // 2, margin)
    else:
        x = cursor[0] + 28
        y = cursor[1] - menu_h // 3
        if x + menu_w > monitor.right - margin:
            x = cursor[0] - menu_w - 28
    return clamp_menu_origin(monitor, menu_w, menu_h, x, y, margin=margin)


def geometry_string(width: int, height: int, x: int, y: int) -> str:
    # Tk needs an explicit sign even when the coordinate is negative.
    return f"{int(width)}x{int(height)}+{int(x)}+{int(y)}"


def os_cursor_pos() -> tuple[int, int] | None:
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        from hand_mouse.win32 import user32

        point = wintypes.POINT()
        if user32().GetCursorPos(ctypes.byref(point)):
            return int(point.x), int(point.y)
    except Exception:
        return None
    return None
