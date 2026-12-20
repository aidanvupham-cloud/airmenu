from hand_mouse.mapping import active_zone_rect, map_normalized, map_to_screen


def test_identity_mapping_without_margin_or_mirror():
    x, y = map_normalized(0.0, 0.0, margin=0.0, mirror=False)
    assert x == 0.0 and y == 0.0
    x, y = map_normalized(1.0, 1.0, margin=0.0, mirror=False)
    assert x == 1.0 and y == 1.0
    x, y = map_normalized(0.25, 0.75, margin=0.0, mirror=False)
    assert abs(x - 0.25) < 1e-9
    assert abs(y - 0.75) < 1e-9


def test_active_zone_stretches_inner_box_to_full_screen():
    x, y = map_normalized(0.20, 0.20, margin=0.20, mirror=False)
    assert abs(x - 0.0) < 1e-9
    assert abs(y - 0.0) < 1e-9
    x, y = map_normalized(0.80, 0.80, margin=0.20, mirror=False)
    assert abs(x - 1.0) < 1e-9
    assert abs(y - 1.0) < 1e-9
    x, y = map_normalized(0.50, 0.50, margin=0.20, mirror=False)
    assert abs(x - 0.5) < 1e-9
    assert abs(y - 0.5) < 1e-9


def test_points_outside_active_zone_clamp_to_edges():
    x, y = map_normalized(0.0, 0.0, margin=0.20, mirror=False)
    assert x == 0.0 and y == 0.0
    x, y = map_normalized(1.0, 1.0, margin=0.20, mirror=False)
    assert x == 1.0 and y == 1.0
    x, y = map_normalized(-0.4, 1.7, margin=0.10, mirror=False)
    assert x == 0.0 and y == 1.0


def test_mirroring_flips_horizontal_axis_only():
    x, y = map_normalized(0.10, 0.30, margin=0.0, mirror=True)
    assert abs(x - 0.90) < 1e-9
    assert abs(y - 0.30) < 1e-9
    # After mirroring, the active zone still maps edges to the screen edges.
    x, y = map_normalized(0.80, 0.20, margin=0.20, mirror=True)
    # mirrored x = 0.20 → left edge of the active box
    assert abs(x - 0.0) < 1e-9
    assert abs(y - 0.0) < 1e-9


def test_screen_mapping_uses_pixel_corners_and_clamps():
    px, py = map_to_screen(
        0.0, 0.0, margin=0.0, mirror=False, screen_width=1920, screen_height=1080
    )
    assert (px, py) == (0, 0)
    px, py = map_to_screen(
        1.0, 1.0, margin=0.0, mirror=False, screen_width=1920, screen_height=1080
    )
    assert (px, py) == (1919, 1079)
    px, py = map_to_screen(
        0.5, 0.5, margin=0.0, mirror=False, screen_width=1920, screen_height=1080
    )
    assert px == 960 or px == 959
    assert 539 <= py <= 540
    px, py = map_to_screen(
        -2.0, 4.0, margin=0.1, mirror=True, screen_width=800, screen_height=600
    )
    assert 0 <= px <= 799
    assert 0 <= py <= 599


def test_active_zone_rect_matches_margin():
    x1, y1, x2, y2 = active_zone_rect(640, 480, 0.10)
    assert x1 == 64
    assert y1 == 48
    assert x2 == 576
    assert y2 == 432
