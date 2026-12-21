import ctypes
from ctypes import wintypes

from hand_mouse.tray import (
    WM_CLOSE,
    WM_LBUTTONUP,
    WM_RBUTTONUP,
    WM_TRAY,
    handle_tray_message,
    tray_event_from_lparam,
)
from hand_mouse.win32 import (
    HWND,
    LPARAM,
    LRESULT,
    SIGNATURES,
    UINT,
    WPARAM,
    apply_signature,
    as_unsigned_pointer,
    configure_dll,
    fits_pointer,
    input_types,
    pointer_bits,
    windows_mouse_input_layout,
)


HWND_64 = 0x00007FF6ABCD1234
LPARAM_64 = 0x00007FF6FFFF0202  # high bits set, low word WM_LBUTTONUP
WPARAM_64 = 0x00007FF612340001


class _FakeFunc:
    argtypes = None
    restype = None


class _FakeDll:
    def __getattr__(self, name: str):
        func = _FakeFunc()
        setattr(self, name, func)
        return func


def test_pointer_sized_types_are_64_bit_on_this_interpreter():
    assert pointer_bits() in {32, 64}
    assert ctypes.sizeof(HWND) == ctypes.sizeof(ctypes.c_void_p)
    assert ctypes.sizeof(LPARAM) == ctypes.sizeof(ctypes.c_void_p)
    assert ctypes.sizeof(WPARAM) == ctypes.sizeof(ctypes.c_void_p)
    assert ctypes.sizeof(LRESULT) == ctypes.sizeof(ctypes.c_void_p)


def test_defwindowproc_and_tray_signatures_are_pointer_safe():
    proc = SIGNATURES["user32.DefWindowProcW"]
    assert proc.argtypes == (HWND, UINT, WPARAM, LPARAM)
    assert proc.restype is LRESULT
    assert SIGNATURES["user32.PostMessageW"].argtypes[0] is HWND
    assert SIGNATURES["user32.PostMessageW"].argtypes[3] is LPARAM
    assert SIGNATURES["user32.CreateWindowExW"].restype is HWND
    assert SIGNATURES["user32.SendMessageW"].restype is LRESULT
    assert SIGNATURES["user32.EnumWindows"].argtypes[1] is LPARAM
    assert SIGNATURES["user32.SetForegroundWindow"].argtypes == (HWND,)
    assert SIGNATURES["user32.ShowWindow"].argtypes[0] is HWND
    assert SIGNATURES["user32.SetCursorPos"].argtypes == (ctypes.c_int, ctypes.c_int)
    assert SIGNATURES["shell32.Shell_NotifyIconW"].argtypes[0] is wintypes.DWORD


def test_configure_dll_applies_argtypes_and_restype():
    dll = _FakeDll()
    configure_dll(dll, "user32")
    assert dll.DefWindowProcW.argtypes == [HWND, UINT, WPARAM, LPARAM]
    assert dll.DefWindowProcW.restype is LRESULT
    assert dll.CreateWindowExW.restype is HWND
    assert dll.EnumDisplayMonitors.argtypes[3] is LPARAM
    assert dll.GetWindowLongPtrW.restype is ctypes.c_ssize_t


def test_64_bit_hwnd_and_lparam_values_survive_conversion():
    assert fits_pointer(HWND_64)
    assert fits_pointer(LPARAM_64)
    assert fits_pointer(WPARAM_64)
    assert as_unsigned_pointer(HWND_64) == HWND_64
    assert as_unsigned_pointer(LPARAM_64) == LPARAM_64
    # ctypes must accept these values once the prototype is pointer-sized.
    assert HWND(HWND_64).value == HWND_64 or int(HWND(HWND_64).value or 0) == HWND_64
    packed = LPARAM(LPARAM_64)
    assert as_unsigned_pointer(packed.value) == LPARAM_64
    fake = _FakeFunc()
    apply_signature(fake, SIGNATURES["user32.DefWindowProcW"])
    converted = [arg(value) for arg, value in zip(fake.argtypes, (HWND_64, WM_TRAY, WPARAM_64, LPARAM_64))]
    assert as_unsigned_pointer(converted[0].value) == HWND_64
    assert as_unsigned_pointer(converted[3].value) == LPARAM_64


def test_tray_handler_reads_mouse_event_from_64_bit_lparam():
    assert tray_event_from_lparam(LPARAM_64) == WM_LBUTTONUP
    clicks: list[str] = []
    handled = handle_tray_message(
        WM_TRAY,
        LPARAM_64,
        on_left=lambda: clicks.append("left"),
        on_right=lambda: clicks.append("right"),
    )
    assert handled == 0
    assert clicks == ["left"]

    right_param = (HWND_64 & ~0xFFFF) | WM_RBUTTONUP
    handled = handle_tray_message(
        WM_TRAY,
        right_param,
        on_left=lambda: clicks.append("left"),
        on_right=lambda: clicks.append("right"),
    )
    assert handled == 0
    assert clicks == ["left", "right"]

    closed: list[str] = []
    assert handle_tray_message(WM_CLOSE, LPARAM_64, on_close=lambda: closed.append("close")) == 0
    assert closed == ["close"]
    # Unhandled messages fall through to DefWindowProcW.
    assert handle_tray_message(0x0001, LPARAM_64) is None


def test_windows_sendinput_layout_is_64_bit_aligned():
    mouse_size, input_size, mi_offset = windows_mouse_input_layout()
    assert mouse_size == 32
    assert input_size == 40
    assert mi_offset == 8
    mouse, keybd, hardware, inp = input_types()
    packed = inp()
    packed.type = 1
    packed.ki = keybd(0x11, 0, 0, 0, 0)
    assert packed.ki.wVk == 0x11
    packed.mi = mouse(1, 2, 0, 0, 0, 0)
    assert packed.mi.dx == 1
    _ = hardware
    import sys

    if sys.platform == "win32" and ctypes.sizeof(ctypes.c_void_p) == 8:
        assert ctypes.sizeof(mouse) == 32
        assert ctypes.sizeof(inp) == 40
