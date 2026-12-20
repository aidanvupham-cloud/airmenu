from hand_mouse.monitors import (
    EDGE_CHARGE_S,
    EdgeJumpController,
    Monitor,
    VirtualDesktop,
    demo_virtual_desktop,
    find_neighbor,
    map_unit_to_desktop,
    map_unit_to_rect,
    normalize_virtual,
)


def _dual() -> VirtualDesktop:
    return demo_virtual_desktop()


def test_demo_desktop_includes_negative_x_left_monitor():
    desktop = _dual()
    left = desktop.monitor_by_index(1)
    primary = desktop.monitor_by_index(2)
    assert left.x == -1920
    assert left.y == 0
    assert primary.primary
    assert desktop.x == -1920
    assert desktop.width == 3840


def test_neighbor_detection_across_negative_origin():
    desktop = _dual()
    left = desktop.monitor_by_index(1)
    primary = desktop.monitor_by_index(2)
    assert find_neighbor(primary, "left", desktop.monitors) == left
    assert find_neighbor(left, "right", desktop.monitors) == primary
    assert find_neighbor(primary, "right", desktop.monitors) is None
    assert find_neighbor(left, "left", desktop.monitors) is None


def test_virtual_desktop_normalization_handles_negative_coordinates():
    desktop = _dual()
    # Left edge of the left monitor maps to absolute 0.
    assert normalize_virtual(-1920, 0, desktop) == (0, 0)
    # Right edge of the primary maps to absolute max.
    ax, ay = normalize_virtual(1919, 1079, desktop)
    assert ax == 65535
    assert ay == 65535
    # Primary origin sits halfway across the virtual desk.
    mid_x, mid_y = normalize_virtual(0, 0, desktop)
    assert 32700 <= mid_x <= 32850
    assert mid_y == 0


def test_span_mapping_covers_the_full_virtual_desktop():
    desktop = _dual()
    assert map_unit_to_desktop(0.0, 0.0, desktop) == (-1920, 0)
    assert map_unit_to_desktop(1.0, 1.0, desktop) == (1919, 1079)
    x, _y = map_unit_to_desktop(0.5, 0.5, desktop)
    assert -5 <= x <= 5


def test_lock_mapping_stays_inside_one_monitor():
    desktop = _dual()
    left = desktop.monitor_by_index(1)
    px, py = map_unit_to_rect(0.0, 0.0, left)
    assert (px, py) == (-1920, 0)
    px, py = map_unit_to_rect(1.0, 1.0, left)
    assert px == -1
    assert py == 1079


def test_edge_jump_charges_then_warps_and_cools_down():
    desktop = _dual()
    controller = EdgeJumpController(charge_s=EDGE_CHARGE_S, cooldown_s=0.45)
    controller.set_monitor(2)
    # Stay in the middle: no charge.
    idle = controller.update(0.00, 0.50, 0.50, desktop, enabled=True)
    assert idle.charge == 0.0
    assert idle.monitor_index == 2

    charging = controller.update(0.10, 0.01, 0.40, desktop, enabled=True)
    assert charging.direction == "left"
    assert 0.0 < charging.charge < 1.0
    assert charging.monitor_index == 2

    jumped = controller.update(0.10 + EDGE_CHARGE_S, 0.01, 0.40, desktop, enabled=True)
    assert jumped.jumped
    assert jumped.monitor_index == 1
    assert jumped.cursor is not None
    # Enter near the right edge of the left monitor.
    assert jumped.cursor[0] < 0
    assert jumped.cursor[0] > -200

    # Cooldown prevents an immediate bounce back even if the hand is still on the edge.
    cooling = controller.update(0.10 + EDGE_CHARGE_S + 0.05, 0.99, 0.40, desktop, enabled=True)
    assert cooling.monitor_index == 1
    assert not cooling.jumped
    assert cooling.charge == 0.0


def test_edge_jump_cycle_walks_monitor_indexes():
    desktop = _dual()
    controller = EdgeJumpController()
    controller.set_monitor(1)
    assert controller.cycle(desktop) == 2
    assert controller.cycle(desktop) == 1


def test_stacked_monitor_above_primary_is_detected():
    primary = Monitor(1, 0, 0, 1920, 1080, True, "MON 1")
    above = Monitor(2, 0, -1080, 1920, 1080, False, "MON 2")
    desktop = VirtualDesktop(0, -1080, 1920, 2160, [primary, above])
    assert find_neighbor(primary, "up", desktop.monitors) == above
    assert normalize_virtual(0, -1080, desktop)[1] == 0
