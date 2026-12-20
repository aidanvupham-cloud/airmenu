from hand_mouse.dpi import dpi_mode, enable_dpi_awareness


def test_dpi_awareness_is_safe_off_windows():
    mode = enable_dpi_awareness()
    assert mode in {"not-windows", "per-monitor-v2", "per-monitor", "system", "failed"}
    assert dpi_mode() == mode
    # Second call is idempotent.
    assert enable_dpi_awareness() == mode
