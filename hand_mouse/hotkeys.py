"""Global pause/resume hotkeys. Failures are non-fatal so the UI button still works."""

from __future__ import annotations

from typing import Callable


class HotkeyListener:
    def __init__(
        self,
        on_toggle: Callable[[], None],
        on_cycle_monitor: Callable[[], None] | None = None,
        on_summon: Callable[[], None] | None = None,
        on_quit: Callable[[], None] | None = None,
    ) -> None:
        self._on_toggle = on_toggle
        self._on_cycle_monitor = on_cycle_monitor
        self._on_summon = on_summon
        self._on_quit = on_quit
        self._listener = None
        self.error: str | None = None

    def start(self) -> None:
        try:
            from pynput import keyboard
        except Exception as exc:  # pragma: no cover - import environment
            self.error = f"Hotkeys unavailable: {exc}"
            return

        bindings = {
            "<ctrl>+<shift>+<space>": self._safe_toggle,
            "<f8>": self._safe_toggle,
        }
        if self._on_cycle_monitor is not None:
            bindings["<f9>"] = self._safe_cycle
            bindings["<ctrl>+<shift>+m"] = self._safe_cycle
        if self._on_summon is not None:
            bindings["<f7>"] = self._safe_summon
            bindings["<ctrl>+<shift>+a"] = self._safe_summon
        if self._on_quit is not None:
            bindings["<ctrl>+<shift>+q"] = self._safe_quit

        try:
            self._listener = keyboard.GlobalHotKeys(bindings)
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

    def _safe_cycle(self) -> None:
        if self._on_cycle_monitor is None:
            return
        try:
            self._on_cycle_monitor()
        except Exception:
            pass

    def _safe_summon(self) -> None:
        if self._on_summon is None:
            return
        try:
            self._on_summon()
        except Exception:
            pass

    def _safe_quit(self) -> None:
        if self._on_quit is None:
            return
        try:
            self._on_quit()
        except Exception:
            pass
