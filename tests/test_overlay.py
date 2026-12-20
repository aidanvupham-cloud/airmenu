from hand_mouse.menu_layout import (
    MENU_H,
    MENU_W,
    geometry_string,
    initial_menu_state,
    monitor_for_point,
    place_menu,
)
from hand_mouse.monitors import demo_virtual_desktop
from hand_mouse.touch import MenuState, SwipeDownSummon
from tests.test_touch import _two_finger_hand


def test_camera_starts_hidden_and_demo_summons_apps_only():
    live = initial_menu_state(demo=False, screenshot=False)
    assert live.open is False
    assert live.camera_visible is False
    demo = initial_menu_state(demo=True, screenshot=False)
    assert demo.open is True
    assert demo.panel == "apps"
    assert demo.camera_visible is False
    shot = initial_menu_state(demo=True, screenshot=True)
    assert shot.camera_visible is False
    menu = MenuState()
    assert menu.camera_visible is False


def test_menu_placement_stays_on_monitor_1_and_monitor_2():
    desktop = demo_virtual_desktop()
    left = desktop.monitor_by_index(1)
    primary = desktop.monitor_by_index(2)

    left_cursor = (-960, 400)
    assert monitor_for_point(desktop, left_cursor) == left
    x, y = place_menu(left, cursor=left_cursor)
    assert left.x <= x
    assert x + MENU_W <= left.right
    assert left.y <= y
    assert y + MENU_H <= left.bottom
    assert x < 0

    right_cursor = (960, 500)
    assert monitor_for_point(desktop, right_cursor) == primary
    x, y = place_menu(primary, cursor=right_cursor)
    assert primary.x <= x
    assert x + MENU_W <= primary.right
    assert primary.y <= y
    assert y + MENU_H <= primary.bottom
    assert x >= 0

    # A cursor jammed into the far corner still keeps the menu on-screen.
    edge = place_menu(left, cursor=(left.x + 2, left.y + 2))
    assert left.x <= edge[0] <= left.right - MENU_W
    assert left.y <= edge[1] <= left.bottom - MENU_H


def test_negative_monitor_geometry_uses_tk_signed_offsets():
    assert geometry_string(380, 628, -1800, 40) == "380x628+-1800+40"


def test_swipe_down_summons_and_swipe_up_dismisses():
    swipe = SwipeDownSummon(min_travel=0.10, max_duration_s=0.40, cooldown_s=0.05)
    assert not swipe.update(0.00, _two_finger_hand(0.42)).summoned
    down = swipe.update(0.16, _two_finger_hand(0.56))
    assert down.summoned
    assert not down.dismissed

    swipe = SwipeDownSummon(min_travel=0.10, max_duration_s=0.40, cooldown_s=0.05)
    assert not swipe.update(0.00, _two_finger_hand(0.56)).dismissed
    up = swipe.update(0.16, _two_finger_hand(0.42))
    assert up.dismissed
    assert not up.summoned

    menu = MenuState()
    menu.summon()
    assert menu.open and menu.panel == "apps"
    menu.collapse()
    assert not menu.open
