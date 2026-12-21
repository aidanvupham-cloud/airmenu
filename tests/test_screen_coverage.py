from hand_mouse.config import AppConfig
from hand_mouse.engine import TrackingEngine
from hand_mouse.mapping import map_normalized, snap_mapped_pixel
from hand_mouse.monitors import (
    MONITOR_LOCK,
    MONITOR_SPAN,
    demo_virtual_desktop,
    map_unit_to_desktop,
    map_unit_to_rect,
    normalize_virtual,
)
from hand_mouse.mouse_backend import NullMouseBackend
from tests.helpers import make_hand, translate_hand


def _corners(margin: float) -> list[tuple[float, float]]:
    return [
        (margin, margin),
        (1.0 - margin, margin),
        (margin, 1.0 - margin),
        (1.0 - margin, 1.0 - margin),
    ]


def test_default_active_zone_margin_is_comfortable():
    margin = AppConfig().active_zone_margin
    assert 0.18 <= margin <= 0.20


def test_active_box_corners_map_to_monitor_corners():
    desktop = demo_virtual_desktop()
    margin = AppConfig().active_zone_margin
    for monitor in desktop.monitors:
        expected = (
            (monitor.x, monitor.y),
            (monitor.right - 1, monitor.y),
            (monitor.x, monitor.bottom - 1),
            (monitor.right - 1, monitor.bottom - 1),
        )
        for (nx, ny), corner in zip(_corners(margin), expected):
            ux, uy = map_normalized(nx, ny, margin=margin, mirror=False)
            px, py = map_unit_to_rect(ux, uy, monitor)
            px, py = snap_mapped_pixel(
                ux,
                uy,
                px,
                py,
                left=monitor.x,
                top=monitor.y,
                right=monitor.right,
                bottom=monitor.bottom,
            )
            assert (px, py) == corner


def test_span_mode_active_box_corners_map_to_virtual_desktop_corners():
    desktop = demo_virtual_desktop()
    margin = AppConfig().active_zone_margin
    expected = (
        (desktop.x, desktop.y),
        (desktop.right - 1, desktop.y),
        (desktop.x, desktop.bottom - 1),
        (desktop.right - 1, desktop.bottom - 1),
    )
    for (nx, ny), corner in zip(_corners(margin), expected):
        ux, uy = map_normalized(nx, ny, margin=margin, mirror=False)
        px, py = map_unit_to_desktop(ux, uy, desktop)
        px, py = snap_mapped_pixel(
            ux,
            uy,
            px,
            py,
            left=desktop.x,
            top=desktop.y,
            right=desktop.right,
            bottom=desktop.bottom,
        )
        assert (px, py) == corner
        ax, ay = normalize_virtual(corner[0], corner[1], desktop)
        if corner[0] == desktop.x and corner[1] == desktop.y:
            assert (ax, ay) == (0, 0)
        if corner[0] == desktop.right - 1 and corner[1] == desktop.bottom - 1:
            assert (ax, ay) == (65535, 65535)


def _palm_at(nx: float, ny: float):
    hand = make_hand()
    from hand_mouse.landmarks import palm_center

    px, py = palm_center(hand)
    return translate_hand(hand, nx - px, ny - py)


def test_engine_pointing_reaches_monitor_and_span_corners():
    desktop = demo_virtual_desktop()
    margin = AppConfig().active_zone_margin
    mouse = NullMouseBackend(desktop=desktop)
    engine = TrackingEngine(
        AppConfig(monitor_mode=MONITOR_LOCK, locked_monitor=2, mirror=False),
        demo=True,
        mouse=mouse,
    )
    engine.set_paused(False)
    engine.set_monitor(2, warp=False)
    monitor = desktop.monitor_by_index(2)
    expected = (
        (monitor.x, monitor.y),
        (monitor.right - 1, monitor.y),
        (monitor.x, monitor.bottom - 1),
        (monitor.right - 1, monitor.bottom - 1),
    )
    for (nx, ny), corner in zip(_corners(margin), expected):
        hand = _palm_at(nx, ny)
        engine._demo_source.read = lambda timestamp, hand=hand: type(
            "Sample",
            (),
            {"frame_bgr": __import__("numpy").zeros((480, 640, 3), dtype="uint8"), "landmarks": hand},
        )()
        engine._smoother.reset()
        engine._step(1.0)
        assert engine.snapshot().cursor == corner
        assert (mouse.x, mouse.y) == corner

    engine.config.monitor_mode = MONITOR_SPAN
    span_expected = (
        (desktop.x, desktop.y),
        (desktop.right - 1, desktop.y),
        (desktop.x, desktop.bottom - 1),
        (desktop.right - 1, desktop.bottom - 1),
    )
    for (nx, ny), corner in zip(_corners(margin), span_expected):
        hand = _palm_at(nx, ny)
        engine._demo_source.read = lambda timestamp, hand=hand: type(
            "Sample",
            (),
            {"frame_bgr": __import__("numpy").zeros((480, 640, 3), dtype="uint8"), "landmarks": hand},
        )()
        engine._smoother.reset()
        engine._step(2.0)
        assert engine.snapshot().cursor == corner
        assert (mouse.x, mouse.y) == corner
