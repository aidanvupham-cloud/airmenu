from tests.helpers import make_hand, make_open_palm, with_overrides
from hand_mouse.landmarks import (
    INDEX_PIP,
    INDEX_TIP,
    Landmark,
    MIDDLE_PIP,
    MIDDLE_TIP,
    PINKY_PIP,
    PINKY_TIP,
    RING_PIP,
    RING_TIP,
    THUMB_TIP,
)
from hand_mouse.touch import (
    MenuState,
    SwipeDownSummon,
    TouchScrollController,
    gesture_readout,
    swipe_pose,
    two_finger_pose,
)


def _two_finger_hand(y: float = 0.45):
    hand = make_hand()
    return with_overrides(
        hand,
        {
            INDEX_TIP: (0.46, y, 0.0),
            INDEX_PIP: (0.46, y + 0.10, 0.0),
            MIDDLE_TIP: (0.54, y, 0.0),
            MIDDLE_PIP: (0.54, y + 0.10, 0.0),
            THUMB_TIP: (0.30, 0.62, 0.0),
            RING_TIP: (0.60, 0.70, 0.0),
            RING_PIP: (0.58, 0.58, 0.0),
            PINKY_TIP: (0.66, 0.72, 0.0),
            PINKY_PIP: (0.64, 0.60, 0.0),
        },
    )


def test_two_finger_pose_requires_extended_index_and_middle():
    assert two_finger_pose(_two_finger_hand())
    curled = with_overrides(
        _two_finger_hand(),
        {
            INDEX_TIP: (0.46, 0.62, 0.0),
            INDEX_PIP: (0.46, 0.50, 0.0),
        },
    )
    assert not two_finger_pose(curled)
    # Open palm keeps ring and pinky extended, so it is not a scroll pose.
    assert not two_finger_pose(make_open_palm())
    assert not two_finger_pose(make_hand())


def test_scroll_controller_emits_wheel_and_freezes_until_release():
    controller = TouchScrollController(dead_zone=0.005, gain=2000.0)
    first = controller.update(_two_finger_hand(0.40), enabled=True)
    assert first.active
    assert first.wheel == 0
    moved = controller.update(_two_finger_hand(0.48), enabled=True)
    assert moved.active
    assert moved.wheel != 0
    released = controller.update(None, enabled=True)
    assert not released.active
    assert released.wheel == 0


def _shift_hand(hand, dy: float):
    return [Landmark(lm.x, lm.y + dy, lm.z) for lm in hand]


def test_swipe_down_summons_after_quick_travel():
    swipe = SwipeDownSummon(min_travel=0.07, max_duration_s=0.58, cooldown_s=0.2)
    assert not swipe.update(0.00, _two_finger_hand(0.30)).summoned
    result = swipe.update(0.18, _two_finger_hand(0.40))
    assert result.summoned


def test_open_hand_downward_flick_summons_menu():
    assert swipe_pose(make_open_palm())
    assert not two_finger_pose(make_open_palm())
    swipe = SwipeDownSummon()
    assert not swipe.update(0.00, make_open_palm()).summoned
    flicked = swipe.update(0.16, _shift_hand(make_open_palm(), 0.10))
    assert flicked.summoned


def test_swipe_survives_a_brief_pose_dropout():
    swipe = SwipeDownSummon(pose_grace_s=0.12)
    assert not swipe.update(0.00, _two_finger_hand(0.30)).summoned
    assert not swipe.update(0.05, None).summoned
    result = swipe.update(0.16, _two_finger_hand(0.42))
    assert result.summoned


def test_gesture_readout_reports_swipe_and_tracking():
    assert gesture_readout(hand_present=True) == "Hand parked"
    assert gesture_readout(hand_present=True, pointing=True) == "Move: Index Up"
    assert gesture_readout(hand_present=True, left_pinch=True) == "Click: Thumb+Index"
    assert gesture_readout(hand_present=True, dragging=True) == "Drag: Thumb+Middle"
    assert gesture_readout(hand_present=True, scrolling=True) == "Scroll"
    assert gesture_readout(hand_present=True, swipe_summon=True) == "Swipe Down -> Menu!"
    assert gesture_readout(hand_present=False) == "Show your hand"


def test_menu_summon_opens_apps_panel_by_default():
    menu = MenuState()
    assert menu.panel == "apps"
    menu.select("displays")
    assert menu.panel == "displays"
    menu.summon()
    assert menu.open
    assert menu.panel == "apps"
    menu.select("control")
    menu.collapse()
    menu.toggle()
    assert menu.open
    assert menu.panel == "apps"
