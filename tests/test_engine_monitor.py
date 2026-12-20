from hand_mouse.config import AppConfig
from hand_mouse.engine import TrackingEngine
from hand_mouse.monitors import demo_virtual_desktop, monitor_center
from hand_mouse.mouse_backend import NullMouseBackend


def test_set_monitor_warps_cursor_to_selected_display_center():
    desktop = demo_virtual_desktop()
    mouse = NullMouseBackend(desktop=desktop)
    engine = TrackingEngine(AppConfig(locked_monitor=2), demo=True, mouse=mouse)
    engine.set_paused(False)
    engine.set_monitor(1, warp=True)
    expected = monitor_center(desktop.monitor_by_index(1))
    assert mouse.x == expected[0]
    assert mouse.y == expected[1]
    assert mouse.x < 0


def test_cycle_monitor_warps_across_negative_origin():
    desktop = demo_virtual_desktop()
    mouse = NullMouseBackend(desktop=desktop)
    engine = TrackingEngine(AppConfig(locked_monitor=1), demo=True, mouse=mouse)
    engine.set_paused(False)
    engine.set_monitor(1, warp=True)
    index = engine.cycle_monitor()
    assert index == 2
    expected = monitor_center(desktop.monitor_by_index(2))
    assert (mouse.x, mouse.y) == expected
    assert mouse.x > 0
