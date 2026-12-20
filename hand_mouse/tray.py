"""Tiny Windows tray icon so AirMenu can stay hidden and still be quit."""

from __future__ import annotations

import sys
import threading
from typing import Callable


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
            import ctypes

            ctypes.windll.user32.PostMessageW(self._hwnd, 0x0010, 0, 0)  # WM_CLOSE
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

        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32
        kernel32 = ctypes.windll.kernel32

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

        class NOTIFYICONDATA(ctypes.Structure):
            _fields_ = (
                ("cbSize", wintypes.DWORD),
                ("hWnd", wintypes.HWND),
                ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT),
                ("hIcon", wintypes.HICON),
                ("szTip", wintypes.WCHAR * 128),
            )

        WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_long, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        def _notify(action: int, hwnd) -> None:
            data = NOTIFYICONDATA()
            data.cbSize = ctypes.sizeof(NOTIFYICONDATA)
            data.hWnd = hwnd
            data.uID = 1
            data.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
            data.uCallbackMessage = WM_TRAY
            data.hIcon = user32.LoadIconW(None, IDI_APPLICATION)
            data.szTip = self._tooltip[:127]
            shell32.Shell_NotifyIconW(action, ctypes.byref(data))

        def _popup(hwnd) -> None:
            menu = user32.CreatePopupMenu()
            user32.AppendMenuW(menu, MF_STRING, 1, "Open AirMenu")
            user32.AppendMenuW(menu, MF_STRING, 2, "Quit")
            point = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(point))
            user32.SetForegroundWindow(hwnd)
            command = user32.TrackPopupMenu(menu, TPM_RETURNCMD, point.x, point.y, 0, hwnd, None)
            user32.DestroyMenu(menu)
            if command == 1 and self._on_show:
                self._on_show()
            elif command == 2 and self._on_quit:
                self._on_quit()

        def _wndproc(hwnd, msg, wparam, lparam):
            if msg == WM_TRAY:
                if lparam == WM_LBUTTONUP and self._on_show:
                    self._on_show()
                elif lparam == WM_RBUTTONUP:
                    _popup(hwnd)
                return 0
            if msg in (WM_CLOSE, WM_DESTROY):
                _notify(NIM_DELETE, hwnd)
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        wndproc = WNDPROC(_wndproc)
        class_name = "AirMenuTrayWindow"

        class WNDCLASS(ctypes.Structure):
            _fields_ = (
                ("style", wintypes.UINT),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
            )

        hinstance = kernel32.GetModuleHandleW(None)
        wndclass = WNDCLASS()
        wndclass.lpfnWndProc = wndproc
        wndclass.hInstance = hinstance
        wndclass.lpszClassName = class_name
        user32.RegisterClassW(ctypes.byref(wndclass))
        hwnd = user32.CreateWindowExW(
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
        self._hwnd = hwnd
        _notify(NIM_ADD, hwnd)

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        self._hwnd = None
