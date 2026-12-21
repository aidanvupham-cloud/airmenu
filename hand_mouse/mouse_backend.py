"""Mouse backends: Win32 SendInput on Windows, a null backend elsewhere."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import Protocol

from hand_mouse.monitors import (
    Monitor,
    VirtualDesktop,
    demo_virtual_desktop,
    detect_virtual_desktop,
    normalize_virtual,
)


class MouseBackend(Protocol):
    def screen_size(self) -> tuple[int, int]: ...

    def virtual_desktop(self) -> VirtualDesktop: ...

    def move(self, x: int, y: int) -> None: ...

    def button_down(self, button: str) -> None: ...

    def button_up(self, button: str) -> None: ...

    def click(self, button: str) -> None: ...

    def wheel(self, delta: int) -> None: ...

    def release_all(self) -> None: ...


@dataclass
class NullMouseBackend:
    """Records mouse actions without touching the OS cursor. Used in tests and demo."""

    width: int = 1920
    height: int = 1080
    x: int = 0
    y: int = 0
    buttons_down: set[str] = field(default_factory=set)
    history: list[tuple] = field(default_factory=list)
    desktop: VirtualDesktop | None = None
    armed: bool = True

    def __post_init__(self) -> None:
        if self.desktop is None:
            monitor = Monitor(1, 0, 0, self.width, self.height, True, "MON 1")
            self.desktop = VirtualDesktop(0, 0, self.width, self.height, [monitor])

    def set_armed(self, armed: bool) -> None:
        self.armed = bool(armed)
        if not self.armed:
            self.release_all()

    def screen_size(self) -> tuple[int, int]:
        desktop = self.virtual_desktop()
        return desktop.width, desktop.height

    def virtual_desktop(self) -> VirtualDesktop:
        assert self.desktop is not None
        return self.desktop

    def move(self, x: int, y: int) -> None:
        if not self.armed:
            return
        self.x = int(x)
        self.y = int(y)
        self.history.append(("move", self.x, self.y))

    def button_down(self, button: str) -> None:
        if not self.armed:
            return
        self.buttons_down.add(button)
        self.history.append(("down", button))

    def button_up(self, button: str) -> None:
        self.buttons_down.discard(button)
        self.history.append(("up", button))

    def click(self, button: str) -> None:
        if not self.armed:
            return
        self.history.append(("click", button))
        self.button_down(button)
        self.button_up(button)

    def wheel(self, delta: int) -> None:
        if not self.armed:
            return
        self.history.append(("wheel", int(delta)))

    def release_all(self) -> None:
        for button in list(self.buttons_down):
            self.button_up(button)
        self.history.append(("release_all",))


class Win32MouseBackend:
    """Low-latency absolute mouse control across the full virtual desktop."""

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise RuntimeError("Win32MouseBackend requires Windows")
        import ctypes

        from hand_mouse.dpi import enable_dpi_awareness
        from hand_mouse.win32 import configure_win32

        enable_dpi_awareness()
        configure_win32()
        self._ctypes = ctypes
        self._user32 = ctypes.windll.user32

        from hand_mouse.win32 import mouse_input_types

        MOUSEINPUT, INPUT = mouse_input_types()
        self._MOUSEINPUT = MOUSEINPUT
        self._INPUT = INPUT
        self._armed = False
        self._input_size = int(ctypes.sizeof(INPUT))
        self._INPUT_MOUSE = 0
        self._MOVE = 0x0001
        self._LEFTDOWN = 0x0002
        self._LEFTUP = 0x0004
        self._RIGHTDOWN = 0x0008
        self._RIGHTUP = 0x0010
        self._ABSOLUTE = 0x8000
        self._VIRTUALDESK = 0x4000
        self._WHEEL = 0x0800
        self._buttons_down: set[str] = set()
        self._desktop = detect_virtual_desktop(demo=False)

    def screen_size(self) -> tuple[int, int]:
        desktop = self.virtual_desktop()
        return desktop.width, desktop.height

    def virtual_desktop(self) -> VirtualDesktop:
        self._desktop = detect_virtual_desktop(demo=False)
        return self._desktop

    def set_armed(self, armed: bool) -> None:
        self._armed = bool(armed)
        if not self._armed:
            self.release_all()

    def move(self, x: int, y: int) -> None:
        if not self._armed:
            return
        # Refresh metrics so a newly attached display is included, then place
        # the cursor in virtual-desktop pixels. SetCursorPos accepts negative
        # coordinates, which Monitor layouts to the left or above the primary use.
        desktop = self.virtual_desktop()
        px = int(x)
        py = int(y)
        px = desktop.x if px < desktop.x else desktop.right - 1 if px >= desktop.right else px
        py = desktop.y if py < desktop.y else desktop.bottom - 1 if py >= desktop.bottom else py
        if not self._user32.SetCursorPos(px, py):
            _log_win32("SetCursorPos", f" ({px}, {py})")
            abs_x, abs_y = normalize_virtual(px, py, desktop)
            self._send(abs_x, abs_y, self._MOVE | self._ABSOLUTE | self._VIRTUALDESK)

    def button_down(self, button: str) -> None:
        if not self._armed:
            return
        flag = self._LEFTDOWN if button == "left" else self._RIGHTDOWN
        self._send(0, 0, flag)
        self._buttons_down.add(button)

    def button_up(self, button: str) -> None:
        flag = self._LEFTUP if button == "left" else self._RIGHTUP
        self._send(0, 0, flag)
        self._buttons_down.discard(button)

    def click(self, button: str) -> None:
        if not self._armed:
            return
        self.button_down(button)
        self.button_up(button)

    def wheel(self, delta: int) -> None:
        if not self._armed:
            return
        self._send(0, 0, self._WHEEL, data=int(delta) & 0xFFFFFFFF)

    def release_all(self) -> None:
        for button in ("left", "right"):
            if button in self._buttons_down:
                self.button_up(button)
        # Always send ups so a stuck OS button cannot survive pause or exit.
        self._send(0, 0, self._LEFTUP)
        self._send(0, 0, self._RIGHTUP)
        self._buttons_down.clear()

    def _send(self, dx: int, dy: int, flags: int, data: int = 0) -> None:
        inp = self._INPUT()
        inp.type = self._INPUT_MOUSE
        inp.mi = self._MOUSEINPUT(dx, dy, data, flags, 0, 0)
        sent = int(self._user32.SendInput(1, self._ctypes.byref(inp), self._input_size) or 0)
        if sent != 1:
            _log_win32("SendInput", f" mouse flags=0x{int(flags):04x} size={self._input_size}")


def _log_win32(call: str, detail: str = "") -> None:
    print(f"AirMenu Win32: {call} failed{detail}", flush=True)



def create_mouse_backend(*, demo: bool = False, force_null: bool = False) -> MouseBackend:
    if demo:
        return NullMouseBackend(desktop=demo_virtual_desktop())
    if force_null or sys.platform != "win32":
        return NullMouseBackend(desktop=detect_virtual_desktop(demo=False))
    return Win32MouseBackend()
