"""64-bit-safe ctypes signatures for the Win32 APIs AirMenu calls."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from dataclasses import dataclass


# Windows uses LLP64: long is 32-bit, while handles and LRESULT are pointer-sized.
LRESULT = ctypes.c_ssize_t
LONG_PTR = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t
HWND = wintypes.HWND
UINT = wintypes.UINT
WPARAM = wintypes.WPARAM
LPARAM = wintypes.LPARAM
BOOL = wintypes.BOOL
DWORD = wintypes.DWORD
HANDLE = wintypes.HANDLE
HICON = wintypes.HICON
HINSTANCE = wintypes.HINSTANCE
HMENU = wintypes.HMENU
HMONITOR = getattr(wintypes, "HMONITOR", wintypes.HANDLE)
HDC = wintypes.HDC
HCURSOR = getattr(wintypes, "HCURSOR", wintypes.HANDLE)
HBRUSH = getattr(wintypes, "HBRUSH", wintypes.HANDLE)
LPCWSTR = wintypes.LPCWSTR
LPWSTR = wintypes.LPWSTR

# WINFUNCTYPE is stdcall and exists only on Windows. CFUNCTYPE keeps imports working elsewhere.
_FUNCTYPE = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)
WNDPROC = _FUNCTYPE(LRESULT, HWND, UINT, WPARAM, LPARAM)
WNDENUMPROC = _FUNCTYPE(BOOL, HWND, LPARAM)
MONITORENUMPROC = _FUNCTYPE(
    BOOL,
    HMONITOR,
    HDC,
    ctypes.POINTER(wintypes.RECT),
    LPARAM,
)


@dataclass(frozen=True)
class Signature:
    argtypes: tuple
    restype: object


# Every Win32 entry point used by AirMenu. Handles and WPARAM/LPARAM stay pointer-sized.
SIGNATURES: dict[str, Signature] = {
    "user32.DefWindowProcW": Signature((HWND, UINT, WPARAM, LPARAM), LRESULT),
    "user32.RegisterClassW": Signature((ctypes.c_void_p,), wintypes.ATOM),
    "user32.CreateWindowExW": Signature(
        (
            DWORD,
            LPCWSTR,
            LPCWSTR,
            DWORD,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            HWND,
            HMENU,
            HINSTANCE,
            ctypes.c_void_p,
        ),
        HWND,
    ),
    "user32.DestroyWindow": Signature((HWND,), BOOL),
    "user32.PostMessageW": Signature((HWND, UINT, WPARAM, LPARAM), BOOL),
    "user32.SendMessageW": Signature((HWND, UINT, WPARAM, LPARAM), LRESULT),
    "user32.LoadIconW": Signature((HINSTANCE, ctypes.c_void_p), HICON),
    "user32.CreatePopupMenu": Signature((), HMENU),
    "user32.AppendMenuW": Signature((HMENU, UINT, ULONG_PTR, LPCWSTR), BOOL),
    "user32.DestroyMenu": Signature((HMENU,), BOOL),
    "user32.TrackPopupMenu": Signature(
        (HMENU, UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, HWND, ctypes.c_void_p),
        BOOL,
    ),
    "user32.GetCursorPos": Signature((ctypes.POINTER(wintypes.POINT),), BOOL),
    "user32.SetForegroundWindow": Signature((HWND,), BOOL),
    "user32.GetForegroundWindow": Signature((), HWND),
    "user32.GetMessageW": Signature((ctypes.POINTER(wintypes.MSG), HWND, UINT, UINT), BOOL),
    "user32.TranslateMessage": Signature((ctypes.POINTER(wintypes.MSG),), BOOL),
    "user32.DispatchMessageW": Signature((ctypes.POINTER(wintypes.MSG),), LRESULT),
    "user32.PostQuitMessage": Signature((ctypes.c_int,), None),
    "user32.EnumDisplayMonitors": Signature((HDC, ctypes.c_void_p, MONITORENUMPROC, LPARAM), BOOL),
    "user32.GetMonitorInfoW": Signature((HMONITOR, ctypes.c_void_p), BOOL),
    "user32.GetSystemMetrics": Signature((ctypes.c_int,), ctypes.c_int),
    "user32.EnumWindows": Signature((WNDENUMPROC, LPARAM), BOOL),
    "user32.IsWindowVisible": Signature((HWND,), BOOL),
    "user32.IsWindow": Signature((HWND,), BOOL),
    "user32.IsIconic": Signature((HWND,), BOOL),
    "user32.GetWindowTextLengthW": Signature((HWND,), ctypes.c_int),
    "user32.GetWindowTextW": Signature((HWND, LPWSTR, ctypes.c_int), ctypes.c_int),
    "user32.GetWindowLongPtrW": Signature((HWND, ctypes.c_int), LONG_PTR),
    "user32.SetWindowLongPtrW": Signature((HWND, ctypes.c_int, LONG_PTR), LONG_PTR),
    "user32.GetWindowLongW": Signature((HWND, ctypes.c_int), wintypes.LONG),
    "user32.SetWindowLongW": Signature((HWND, ctypes.c_int, wintypes.LONG), wintypes.LONG),
    "user32.GetWindow": Signature((HWND, UINT), HWND),
    "user32.ShowWindow": Signature((HWND, ctypes.c_int), BOOL),
    "user32.GetWindowThreadProcessId": Signature((HWND, ctypes.c_void_p), DWORD),
    "user32.AttachThreadInput": Signature((DWORD, DWORD, BOOL), BOOL),
    "user32.BringWindowToTop": Signature((HWND,), BOOL),
    "user32.SetCursorPos": Signature((ctypes.c_int, ctypes.c_int), BOOL),
    "user32.SendInput": Signature((UINT, ctypes.c_void_p, ctypes.c_int), UINT),
    "user32.keybd_event": Signature((wintypes.BYTE, wintypes.BYTE, DWORD, ULONG_PTR), None),
    "user32.SetProcessDpiAwarenessContext": Signature((HANDLE,), BOOL),
    "user32.SetProcessDPIAware": Signature((), BOOL),
    "shell32.Shell_NotifyIconW": Signature((DWORD, ctypes.c_void_p), BOOL),
    "kernel32.GetModuleHandleW": Signature((LPCWSTR,), HINSTANCE),
    "kernel32.GetCurrentThreadId": Signature((), DWORD),
    "shcore.SetProcessDpiAwareness": Signature((ctypes.c_int,), ctypes.c_long),
}


def pointer_bits() -> int:
    return ctypes.sizeof(ctypes.c_void_p) * 8


def as_unsigned_pointer(value: int) -> int:
    """Normalize a handle or LPARAM to an unsigned pointer-sized integer."""
    bits = pointer_bits()
    mask = (1 << bits) - 1
    return int(value) & mask


def fits_pointer(value: int) -> bool:
    bits = pointer_bits()
    number = int(value)
    return -(1 << (bits - 1)) <= number <= (1 << bits) - 1


def signature_names() -> tuple[str, ...]:
    return tuple(SIGNATURES)


def apply_signature(func, signature: Signature) -> None:
    func.argtypes = list(signature.argtypes)
    func.restype = signature.restype


def configure_dll(dll, prefix: str) -> None:
    for name, signature in SIGNATURES.items():
        lib, _, func_name = name.partition(".")
        if lib != prefix:
            continue
        try:
            func = getattr(dll, func_name)
        except AttributeError:
            continue
        apply_signature(func, signature)


def configure_win32() -> None:
    """Apply 64-bit-safe prototypes. Safe to call more than once."""
    if sys.platform != "win32":
        return
    configure_dll(ctypes.windll.user32, "user32")
    configure_dll(ctypes.windll.shell32, "shell32")
    configure_dll(ctypes.windll.kernel32, "kernel32")
    try:
        configure_dll(ctypes.windll.shcore, "shcore")
    except Exception:
        pass


def user32():
    configure_win32()
    return ctypes.windll.user32


def shell32():
    configure_win32()
    return ctypes.windll.shell32


def kernel32():
    configure_win32()
    return ctypes.windll.kernel32


def input_types():
    """Return Win32 MOUSEINPUT / KEYBDINPUT / HARDWAREINPUT / INPUT structures.

    On 64-bit Windows, INPUT must be 40 bytes: DWORD type, 4 bytes of padding,
    then a union large enough for MOUSEINPUT with ULONG_PTR dwExtraInfo.
    A too-small struct makes SendInput return 0 without moving the cursor.
    """
    from ctypes import wintypes

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = (
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        )

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = (
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        )

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = (
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        )

    class INPUTUNION(ctypes.Union):
        _fields_ = (
            ("mi", MOUSEINPUT),
            ("ki", KEYBDINPUT),
            ("hi", HARDWAREINPUT),
        )

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = (
            ("type", wintypes.DWORD),
            ("u", INPUTUNION),
        )

    return MOUSEINPUT, KEYBDINPUT, HARDWAREINPUT, INPUT


def mouse_input_types():
    """Return Win32 MOUSEINPUT / INPUT structures with union alignment."""
    mouse, _key, _hardware, inp = input_types()
    return mouse, inp


def windows_mouse_input_layout() -> tuple[int, int, int]:
    """MOUSEINPUT size, INPUT size, and mi offset for 64-bit Windows LLP64."""

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = (
            ("dx", ctypes.c_int32),
            ("dy", ctypes.c_int32),
            ("mouseData", ctypes.c_uint32),
            ("dwFlags", ctypes.c_uint32),
            ("time", ctypes.c_uint32),
            ("dwExtraInfo", ctypes.c_uint64),
        )

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = (
            ("wVk", ctypes.c_uint16),
            ("wScan", ctypes.c_uint16),
            ("dwFlags", ctypes.c_uint32),
            ("time", ctypes.c_uint32),
            ("dwExtraInfo", ctypes.c_uint64),
        )

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = (
            ("uMsg", ctypes.c_uint32),
            ("wParamL", ctypes.c_uint16),
            ("wParamH", ctypes.c_uint16),
        )

    class INPUTUNION(ctypes.Union):
        _fields_ = (
            ("mi", MOUSEINPUT),
            ("ki", KEYBDINPUT),
            ("hi", HARDWAREINPUT),
        )

    class INPUT(ctypes.Structure):
        _fields_ = (
            ("type", ctypes.c_uint32),
            ("u", INPUTUNION),
        )

    return ctypes.sizeof(MOUSEINPUT), ctypes.sizeof(INPUT), INPUT.u.offset
