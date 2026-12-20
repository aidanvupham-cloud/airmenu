"""Open-window switcher and pinned quick-launch apps for AirMenu."""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence


WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
GW_OWNER = 4
SW_RESTORE = 9
SW_SHOW = 5

AIRMENU_TITLES = (
    "airmenu",
    "airmenu camera",
    "hand mouse",
    "hand mouse controller",
    "handmousecontroller",
)

PINNED_EXTENSIONS = {".exe", ".lnk", ".bat", ".cmd"}


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    title: str
    visible: bool = True
    ex_style: int = 0
    owner: int = 0
    tool_window: bool = False

    @property
    def is_tool_window(self) -> bool:
        if self.tool_window:
            return True
        if self.ex_style & WS_EX_TOOLWINDOW and not (self.ex_style & WS_EX_APPWINDOW):
            return True
        return False


@dataclass
class AppActionLog:
    history: list[tuple] = field(default_factory=list)


def default_pinned_apps() -> list[dict[str, str]]:
    """Helpful Windows shortcuts. Demo / Linux uses the same labels."""
    if sys.platform == "win32":
        windir = os.environ.get("WINDIR") or r"C:\Windows"
        system32 = str(Path(windir) / "System32")
        return [
            {"name": "Browser", "path": _windows_browser_path()},
            {"name": "File Explorer", "path": str(Path(windir) / "explorer.exe")},
            {"name": "Calculator", "path": str(Path(system32) / "calc.exe")},
            {"name": "Notepad", "path": str(Path(system32) / "notepad.exe")},
            {"name": "Terminal", "path": _windows_terminal_path()},
        ]
    return [
        {"name": "Browser", "path": "browser"},
        {"name": "File Explorer", "path": "explorer"},
        {"name": "Calculator", "path": "calculator"},
        {"name": "Notepad", "path": "notepad"},
        {"name": "Terminal", "path": "terminal"},
    ]


def sanitize_pinned_apps(raw: object) -> list[dict[str, str]]:
    if raw is None or not isinstance(raw, list):
        return default_pinned_apps()
    cleaned: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        path = str(item.get("path") or "").strip()
        if not name or not path:
            continue
        key = path.replace("\\", "/").lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append({"name": name[:48], "path": path})
    return cleaned


def add_pinned_app(
    pinned: Sequence[dict[str, str]],
    path: str,
    name: str | None = None,
) -> list[dict[str, str]]:
    path = str(path).strip()
    if not path:
        return sanitize_pinned_apps(list(pinned))
    label = (name or Path(path).stem or "App").strip() or "App"
    current = sanitize_pinned_apps(list(pinned))
    key = path.replace("\\", "/").lower()
    for item in current:
        if item["path"].replace("\\", "/").lower() == key:
            item["name"] = label[:48]
            return current
    current.append({"name": label[:48], "path": path})
    return current


def remove_pinned_app(pinned: Sequence[dict[str, str]], path: str) -> list[dict[str, str]]:
    key = str(path).replace("\\", "/").lower()
    return [
        item
        for item in sanitize_pinned_apps(list(pinned))
        if item["path"].replace("\\", "/").lower() != key
    ]


def is_airmenu_window(title: str, hwnd: int = 0, own_hwnds: Iterable[int] | None = None) -> bool:
    if own_hwnds and int(hwnd) in {int(value) for value in own_hwnds}:
        return True
    lowered = (title or "").strip().lower()
    if lowered in AIRMENU_TITLES:
        return True
    return lowered.startswith("airmenu ") or lowered.startswith("hand mouse")


def should_include_window(
    window: WindowInfo,
    *,
    own_hwnds: Iterable[int] | None = None,
) -> bool:
    if not window.visible:
        return False
    title = (window.title or "").strip()
    if not title:
        return False
    if window.is_tool_window:
        return False
    if is_airmenu_window(title, window.hwnd, own_hwnds):
        return False
    return True


def filter_windows(
    windows: Sequence[WindowInfo],
    *,
    own_hwnds: Iterable[int] | None = None,
) -> list[WindowInfo]:
    kept: list[WindowInfo] = []
    seen: set[int] = set()
    for window in windows:
        if window.hwnd in seen:
            continue
        if should_include_window(window, own_hwnds=own_hwnds):
            kept.append(window)
            seen.add(window.hwnd)
    return kept


def demo_open_windows() -> list[WindowInfo]:
    """Realistic sample windows for --demo / Linux so the Apps panel is testable."""
    samples = [
        WindowInfo(101, "Browser — AirMenu Docs", True, 0, 0),
        WindowInfo(102, "File Explorer — Downloads", True, 0, 0),
        WindowInfo(103, "Notepad — notes.txt", True, 0, 0),
        WindowInfo(104, "Calculator", True, 0, 0),
        WindowInfo(105, "Terminal — PowerShell", True, 0, 0),
        WindowInfo(106, "Mail — Inbox", True, 0, 0),
        # These should be filtered out of the live switcher.
        WindowInfo(201, "", True, 0, 0),
        WindowInfo(202, "Hidden Helper", False, 0, 0),
        WindowInfo(203, "Volume Overlay", True, WS_EX_TOOLWINDOW, 0, True),
        WindowInfo(204, "AirMenu", True, 0, 0),
        WindowInfo(205, "Hand Mouse Controller", True, 0, 0),
    ]
    return samples


def list_open_windows(
    *,
    demo: bool = False,
    own_hwnds: Iterable[int] | None = None,
) -> list[WindowInfo]:
    if demo or sys.platform != "win32":
        return filter_windows(demo_open_windows(), own_hwnds=own_hwnds)
    try:
        return filter_windows(_enum_windows(), own_hwnds=own_hwnds)
    except Exception:
        return []


def focus_window(
    hwnd: int,
    *,
    demo: bool = False,
    log: AppActionLog | None = None,
) -> bool:
    if log is not None:
        log.history.append(("focus", int(hwnd)))
    if demo or sys.platform != "win32":
        return True
    return _focus_windows_hwnd(int(hwnd))


def launch_app(
    path: str,
    *,
    demo: bool = False,
    log: AppActionLog | None = None,
) -> bool:
    path = str(path).strip()
    if log is not None:
        log.history.append(("launch", path))
    if not path:
        return False
    if demo or sys.platform != "win32":
        return True
    return _launch_windows_path(path)


def app_name_from_path(path: str) -> str:
    stem = Path(path).stem.strip()
    return stem or "App"


def _windows_browser_path() -> str:
    candidates = [
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        / "Microsoft"
        / "Edge"
        / "Application"
        / "msedge.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
        / "Microsoft"
        / "Edge"
        / "Application"
        / "msedge.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        / "Google"
        / "Chrome"
        / "Application"
        / "chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return "msedge.exe"


def _windows_terminal_path() -> str:
    local = os.environ.get("LOCALAPPDATA") or ""
    wt = Path(local) / "Microsoft" / "WindowsApps" / "wt.exe"
    if wt.is_file():
        return str(wt)
    windir = os.environ.get("WINDIR") or r"C:\Windows"
    cmd = Path(windir) / "System32" / "cmd.exe"
    return str(cmd) if cmd.is_file() else "cmd.exe"


def _enum_windows() -> list[WindowInfo]:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    results: list[WindowInfo] = []

    GetWindowLong = getattr(user32, "GetWindowLongPtrW", None) or user32.GetWindowLongW
    GetWindowLong.restype = ctypes.c_ssize_t if hasattr(ctypes, "c_ssize_t") else ctypes.c_long

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _callback(hwnd, _lparam):
        visible = bool(user32.IsWindowVisible(hwnd))
        length = int(user32.GetWindowTextLengthW(hwnd))
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        try:
            ex_style = int(GetWindowLong(hwnd, -20))
        except Exception:
            ex_style = 0
        owner = int(user32.GetWindow(hwnd, GW_OWNER) or 0)
        results.append(
            WindowInfo(
                hwnd=int(hwnd),
                title=title,
                visible=visible,
                ex_style=ex_style,
                owner=owner,
                tool_window=bool(ex_style & WS_EX_TOOLWINDOW and not (ex_style & WS_EX_APPWINDOW)),
            )
        )
        return True

    user32.EnumWindows(WNDENUMPROC(_callback), 0)
    return results


def _focus_windows_hwnd(hwnd: int) -> bool:
    import ctypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    if not user32.IsWindow(hwnd):
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    else:
        user32.ShowWindow(hwnd, SW_SHOW)

    foreground = user32.GetForegroundWindow()
    current_thread = kernel32.GetCurrentThreadId()
    foreground_thread = user32.GetWindowThreadProcessId(foreground, None)
    target_thread = user32.GetWindowThreadProcessId(hwnd, None)
    attached_fg = False
    attached_target = False
    try:
        if foreground_thread and foreground_thread != current_thread:
            attached_fg = bool(user32.AttachThreadInput(current_thread, foreground_thread, True))
        if target_thread and target_thread != current_thread:
            attached_target = bool(user32.AttachThreadInput(current_thread, target_thread, True))
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached_target:
            user32.AttachThreadInput(current_thread, target_thread, False)
        if attached_fg:
            user32.AttachThreadInput(current_thread, foreground_thread, False)
    return True


def _launch_windows_path(path: str) -> bool:
    try:
        os.startfile(path)  # type: ignore[attr-defined]
        return True
    except OSError:
        try:
            subprocess.Popen([path], shell=False)
            return True
        except OSError:
            try:
                subprocess.Popen(path, shell=True)
                return True
            except OSError:
                return False
