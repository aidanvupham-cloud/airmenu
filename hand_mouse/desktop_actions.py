"""Everyday desktop actions used by the AirMenu quick pad."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field


@dataclass
class ActionLog:
    history: list[str] = field(default_factory=list)

    def run(self, action: str) -> None:
        self.history.append(action)
        if sys.platform != "win32":
            return
        _run_windows(action)


def _run_windows(action: str) -> None:
    from hand_mouse.win32 import user32 as load_user32

    vk = {
        "play_pause": 0xB3,
        "vol_up": 0xAF,
        "vol_down": 0xAE,
        "mute": 0xAD,
    }
    user32 = load_user32()
    if action in vk:
        code = vk[action]
        user32.keybd_event(code, 0, 0, 0)
        user32.keybd_event(code, 0, 2, 0)
        return
    if action == "alt_tab":
        user32.keybd_event(0x12, 0, 0, 0)  # Alt
        user32.keybd_event(0x09, 0, 0, 0)  # Tab
        user32.keybd_event(0x09, 0, 2, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        return
    if action == "show_desktop":
        user32.keybd_event(0x5B, 0, 0, 0)  # Win
        user32.keybd_event(0x44, 0, 0, 0)  # D
        user32.keybd_event(0x44, 0, 2, 0)
        user32.keybd_event(0x5B, 0, 2, 0)
