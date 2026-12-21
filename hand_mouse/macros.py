"""Keyboard macros for the AirMenu Macros panel."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import Protocol, Sequence


STARTER_MACROS: tuple[tuple[str, str], ...] = (
    ("Copy", "ctrl+c"),
    ("Paste", "ctrl+v"),
    ("Undo", "ctrl+z"),
    ("Switch App", "alt+tab"),
    ("New Tab", "ctrl+t"),
    ("Close Tab", "ctrl+w"),
    ("Screenshot", "win+shift+s"),
    ("Play / Pause", "media_play_pause"),
    ("Mute", "volume_mute"),
)

MODIFIER_ORDER = ("ctrl", "shift", "alt", "win")

VK = {
    "ctrl": 0x11,
    "control": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "menu": 0x12,
    "win": 0x5B,
    "lwin": 0x5B,
    "rwin": 0x5C,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "insert": 0x2D,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "media_play_pause": 0xB3,
    "play_pause": 0xB3,
    "media_next": 0xB0,
    "media_prev": 0xB1,
    "volume_mute": 0xAD,
    "mute": 0xAD,
    "volume_up": 0xAF,
    "volume_down": 0xAE,
    "printscreen": 0x2C,
    "snapshot": 0x2C,
}

for _index, _letter in enumerate("abcdefghijklmnopqrstuvwxyz"):
    VK[_letter] = 0x41 + _index
for _digit in range(10):
    VK[str(_digit)] = 0x30 + _digit
for _fn in range(1, 25):
    VK[f"f{_fn}"] = 0x70 + _fn - 1

EXTENDED_KEYS = {
    0x5B,
    0x5C,
    0x21,
    0x22,
    0x23,
    0x24,
    0x25,
    0x26,
    0x27,
    0x28,
    0x2D,
    0x2E,
    0xA3,
    0xA5,
    0xB0,
    0xB1,
    0xB3,
    0xAD,
    0xAF,
    0xAE,
}

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1


class MacroError(ValueError):
    """Raised when a key combo cannot be parsed."""


@dataclass(frozen=True)
class KeyCombo:
    modifiers: tuple[str, ...]
    key: str
    vk: int
    modifier_vks: tuple[int, ...]


@dataclass(frozen=True)
class KeyEvent:
    vk: int
    down: bool
    extended: bool = False


class KeyboardBackend(Protocol):
    def send(self, events: Sequence[KeyEvent]) -> None: ...


@dataclass
class NullKeyboardBackend:
    """Records key events without touching the OS. Used in tests and on Linux."""

    history: list[tuple] = field(default_factory=list)
    events: list[KeyEvent] = field(default_factory=list)

    def send(self, events: Sequence[KeyEvent]) -> None:
        for event in events:
            self.events.append(event)
            self.history.append(("down" if event.down else "up", event.vk, event.extended))


class Win32KeyboardBackend:
    """64-bit-safe KEYBDINPUT SendInput path."""

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise RuntimeError("Win32KeyboardBackend requires Windows")
        import ctypes

        from hand_mouse.win32 import configure_win32, input_types

        configure_win32()
        self._ctypes = ctypes
        self._user32 = ctypes.windll.user32
        _mouse, keybd, _hardware, inp = input_types()
        self._KEYBDINPUT = keybd
        self._INPUT = inp
        self._input_size = int(ctypes.sizeof(inp))

    def send(self, events: Sequence[KeyEvent]) -> None:
        if not events:
            return
        array_type = self._INPUT * len(events)
        packet = array_type()
        for index, event in enumerate(events):
            flags = 0
            if event.extended:
                flags |= KEYEVENTF_EXTENDEDKEY
            if not event.down:
                flags |= KEYEVENTF_KEYUP
            packet[index].type = INPUT_KEYBOARD
            packet[index].ki = self._KEYBDINPUT(int(event.vk), 0, flags, 0, 0)
        sent = int(
            self._user32.SendInput(len(events), self._ctypes.byref(packet), self._input_size) or 0
        )
        if sent != len(events):
            print(
                f"AirMenu Win32: SendInput failed keyboard events={len(events)} sent={sent} size={self._input_size}",
                flush=True,
            )


def default_macros() -> list[dict[str, str]]:
    return [{"name": name, "combo": combo} for name, combo in STARTER_MACROS]


def sanitize_macros(raw: object) -> list[dict[str, str]]:
    if raw is None:
        return default_macros()
    if not isinstance(raw, list):
        return default_macros()
    cleaned: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        combo = str(item.get("combo") or "").strip()
        if not name or not combo:
            continue
        try:
            parse_key_combo(combo)
        except MacroError:
            continue
        key = (name.lower(), combo.lower())
        if key in seen:
            continue
        seen.add(key)
        cleaned.append({"name": name[:40], "combo": combo[:40]})
    return cleaned


def add_macro(macros: Sequence[dict[str, str]], name: str, combo: str) -> list[dict[str, str]]:
    parse_key_combo(combo)
    updated = sanitize_macros(list(macros))
    updated.append({"name": str(name).strip()[:40], "combo": str(combo).strip()[:40]})
    return sanitize_macros(updated)


def remove_macro(macros: Sequence[dict[str, str]], index: int) -> list[dict[str, str]]:
    updated = list(sanitize_macros(list(macros)))
    if 0 <= int(index) < len(updated):
        del updated[int(index)]
    return updated


def parse_key_combo(combo: str) -> KeyCombo:
    text = str(combo or "").strip().lower().replace(" ", "")
    if not text:
        raise MacroError("Key combo is empty.")
    parts = [part for part in text.replace("-", "+").split("+") if part]
    if not parts:
        raise MacroError("Key combo is empty.")
    modifiers: list[str] = []
    key: str | None = None
    for part in parts:
        canonical = _canonical_token(part)
        if canonical in MODIFIER_ORDER:
            if canonical not in modifiers:
                modifiers.append(canonical)
            continue
        if key is not None:
            raise MacroError(f"Key combo has more than one main key: {combo}")
        key = canonical
    if key is None:
        if len(modifiers) == 1:
            key = modifiers[0]
            modifiers = []
        else:
            raise MacroError(f"Key combo is missing a main key: {combo}")
    if key not in VK:
        raise MacroError(f"Unknown key: {key}")
    ordered = tuple(mod for mod in MODIFIER_ORDER if mod in modifiers)
    return KeyCombo(
        modifiers=ordered,
        key=key,
        vk=VK[key],
        modifier_vks=tuple(VK[mod] for mod in ordered),
    )


def combo_events(combo: str | KeyCombo) -> list[KeyEvent]:
    parsed = combo if isinstance(combo, KeyCombo) else parse_key_combo(combo)
    events: list[KeyEvent] = []
    for vk in parsed.modifier_vks:
        events.append(KeyEvent(vk=vk, down=True, extended=vk in EXTENDED_KEYS))
    events.append(KeyEvent(vk=parsed.vk, down=True, extended=parsed.vk in EXTENDED_KEYS))
    events.append(KeyEvent(vk=parsed.vk, down=False, extended=parsed.vk in EXTENDED_KEYS))
    for vk in reversed(parsed.modifier_vks):
        events.append(KeyEvent(vk=vk, down=False, extended=vk in EXTENDED_KEYS))
    return events


def create_keyboard_backend(*, force_null: bool = False) -> KeyboardBackend:
    if force_null or sys.platform != "win32":
        return NullKeyboardBackend()
    return Win32KeyboardBackend()


def restore_foreground_window(hwnd: int | None) -> bool:
    """Put the previously active desktop app back in front before a macro fires."""
    if sys.platform != "win32" or not hwnd:
        return False
    from hand_mouse.apps import focus_window

    return bool(focus_window(int(hwnd), demo=False))


def execute_macro(
    combo: str,
    *,
    backend: KeyboardBackend | None = None,
    target_hwnd: int | None = None,
) -> list[KeyEvent]:
    events = combo_events(combo)
    if target_hwnd:
        restore_foreground_window(target_hwnd)
    sender = backend or create_keyboard_backend()
    sender.send(events)
    return events


def _canonical_token(token: str) -> str:
    aliases = {
        "control": "ctrl",
        "ctl": "ctrl",
        "option": "alt",
        "windows": "win",
        "cmd": "win",
        "super": "win",
        "return": "enter",
        "escape": "esc",
        "playpause": "media_play_pause",
        "play/pause": "media_play_pause",
        "mediaplaypause": "media_play_pause",
        "volumemute": "volume_mute",
    }
    return aliases.get(token, token)
