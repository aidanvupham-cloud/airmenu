"""Tiny Windows tray icon so AirMenu can stay hidden and still be quit."""

from __future__ import annotations

import sys
import threading
from typing import Callable

from hand_mouse.win32 import LPARAM, as_unsigned_pointer


WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_USER = 0x0400
WM_TRAY = WM_USER + 20
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
NIM_ADD = 0
NIM_DELETE = 2
NIF_MESSAGE = 0x01
NIF_ICON = 0x02
NIF_TIP = 0x04
IDI_APPLICATION = 32512
TPM_RETURNCMD = 0x0100
MF_STRING = 0x0000


def tray_event_from_lparam(lparam: int) -> int:
    """Tray callbacks pack the mouse message in the low word of LPARAM."""
    return as_unsigned_pointer(lparam) & 0xFFFF


def handle_tray_message(
    msg: int,
    lparam: int,
    *,
    on_left: Callable[[], None] | None = None,
    on_right: Callable[[], None] | None = None,
    on_close: Callable[[], None] | None = None,
) -> int | None:
    """Return an LRESULT for handled messages, or None to call DefWindowProcW."""
    if msg == WM_TRAY:
        event = tray_event_from_lparam(lparam)
        if event == WM_LBUTTONUP and on_left is not None:
            on_left()
        elif event == WM_RBUTTONUP and on_right is not None:
            on_right()
        return 0
    if msg in (WM_CLOSE, WM_DESTROY):
        if on_close is not None:
            on_close()
        return 0
    return None


class TrayIcon:
    def __init__(
        self,
        *,
        on_show: Callable[[], None] | None = None,
        on_quit: Callable[[], None] | None = None,
        tooltip: str = "AirMenu — F7 open, Ctrl+Shift+Q quit",
    ) -> None:
        self._on_show = on_show
        self._on_quit = on_quit
        self._tooltip = tooltip
        self._thread: threading.Thread | None = None
        self._hwnd = None
        self._wndproc = None
        self.error: str | None = None

    def start(self) -> None:
        if sys.platform != "win32":
            return
        self._thread = threading.Thread(target=self._run, name="airmenu-tray", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if sys.platform != "win32" or self._hwnd is None:
            return
        try:
            from hand_mouse.win32 import user32

            user32().PostMessageW(self._hwnd, WM_CLOSE, 0, 0)
        except Exception:
            pass

    def _run(self) -> None:
        try:
            self._message_loop()
        except Exception as exc:
            self.error = str(exc)

    def _message_loop(self) -> None:
        import ctypes
        from ctypes import wintypes

        from hand_mouse.win32 import (
            HICON,
            HWND,
            LRESULT,
            UINT,
            WNDPROC,
            WPARAM,
            configure_win32,
            kernel32,
            shell32,
            user32,
        )

        configure_win32()
        user32_dll = user32()
        shell32_dll = shell32()
        kernel32_dll = kernel32()

        class NOTIFYICONDATAW(ctypes.Structure):
            _fields_ = (
                ("cbSize", wintypes.DWORD),
                ("hWnd", HWND),
                ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT),
                ("hIcon", HICON),
                ("szTip", wintypes.WCHAR * 128),
                ("dwState", wintypes.DWORD),
                ("dwStateMask", wintypes.DWORD),
                ("szInfo", wintypes.WCHAR * 256),
                ("uVersion", wintypes.UINT),
                ("szInfoTitle", wintypes.WCHAR * 64),
                ("dwInfoFlags", wintypes.DWORD),
                ("guidItem", ctypes.c_byte * 16),
                ("hBalloonIcon", HICON),
            )

        class WNDCLASSW(ctypes.Structure):
            _fields_ = (
                ("style", wintypes.UINT),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", HICON),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HANDLE),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
            )

        def _notify(action: int, hwnd) -> None:
            data = NOTIFYICONDATAW()
            data.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            data.hWnd = hwnd
            data.uID = 1
            data.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
            data.uCallbackMessage = WM_TRAY
            data.hIcon = user32_dll.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))
            data.szTip = self._tooltip[:127]
            shell32_dll.Shell_NotifyIconW(action, ctypes.byref(data))

        def _popup(hwnd) -> None:
            menu = user32_dll.CreatePopupMenu()
            if not menu:
                return
            user32_dll.AppendMenuW(menu, MF_STRING, 1, "Open AirMenu")
            user32_dll.AppendMenuW(menu, MF_STRING, 2, "Quit")
            point = wintypes.POINT()
            user32_dll.GetCursorPos(ctypes.byref(point))
            user32_dll.SetForegroundWindow(hwnd)
            command = user32_dll.TrackPopupMenu(
                menu, TPM_RETURNCMD, point.x, point.y, 0, hwnd, None
            )
            user32_dll.DestroyMenu(menu)
            if command == 1 and self._on_show:
                self._on_show()
            elif command == 2 and self._on_quit:
                self._on_quit()

        def _wndproc(hwnd, msg, wparam, lparam):
            try:
                handled = handle_tray_message(
                    int(msg),
                    int(lparam),
                    on_left=self._on_show,
                    on_right=lambda: _popup(hwnd),
                    on_close=lambda: _notify(NIM_DELETE, hwnd),
                )
                if handled is not None:
                    if int(msg) in (WM_CLOSE, WM_DESTROY):
                        user32_dll.PostQuitMessage(0)
                    return handled
                return user32_dll.DefWindowProcW(hwnd, msg, wparam, lparam)
            except Exception as exc:
                self.error = str(exc)
                return 0

        # Keep the stdcall callback alive for the lifetime of the tray thread.
        self._wndproc = WNDPROC(_wndproc)
        class_name = "AirMenuTrayWindow"

        hinstance = kernel32_dll.GetModuleHandleW(None)
        wndclass = WNDCLASSW()
        wndclass.lpfnWndProc = self._wndproc
        wndclass.hInstance = hinstance
        wndclass.lpszClassName = class_name
        atom = user32_dll.RegisterClassW(ctypes.byref(wndclass))
        if not atom:
            # 1410 = ERROR_CLASS_ALREADY_EXISTS, which is fine on relaunch.
            err = ctypes.GetLastError() if hasattr(ctypes, "GetLastError") else 0
            if err not in (0, 1410):
                self.error = f"RegisterClassW failed ({err})"
                return

        hwnd = user32_dll.CreateWindowExW(
            0,
            class_name,
            "AirMenuTray",
            0,
            0,
            0,
            0,
            0,
            None,
            None,
            hinstance,
            None,
        )
        if not hwnd:
            self.error = "CreateWindowExW failed"
            return
        self._hwnd = hwnd
        _notify(NIM_ADD, hwnd)

        msg = wintypes.MSG()
        while True:
            result = user32_dll.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if result == 0 or result == -1:
                break
            user32_dll.TranslateMessage(ctypes.byref(msg))
            user32_dll.DispatchMessageW(ctypes.byref(msg))
        if self._hwnd:
            user32_dll.DestroyWindow(self._hwnd)
        self._hwnd = None
        _ = (LPARAM, LRESULT, UINT, WPARAM)
