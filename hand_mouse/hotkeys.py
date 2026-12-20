"""Global pause/resume hotkeys. Failures are non-fatal so the UI button still works."""

from __future__ import annotations

from typing import Callable


class HotkeyListener:
    def __init__(self, on_toggle: Callable[[], None]) -> None:
        self._on_toggle = on_toggle
        self._listener = None
        self.error: str | None = None

    def start(self) -> None:
        try:
            from pynput import keyboard
        except Exception as exc:  # pragma: no cover - import environment
            self.error = f"Hotkeys unavailable: {exc}"
            return

        try:
            self._listener = keyboard.GlobalHotKeys(
                {
                    "<ctrl>+<shift>+<space>": self._safe_toggle,
                    "<f8>": self._safe_toggle,
                }
            )
            self._listener.start()
        except Exception as exc:
            self.error = f"Hotkeys unavailable: {exc}"
            self._listener = None

    def stop(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None

    def _safe_toggle(self) -> None:
        try:
            self._on_toggle()
        except Exception:
            pass
