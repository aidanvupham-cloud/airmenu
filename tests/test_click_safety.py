from hand_mouse.config import AppConfig
from hand_mouse.engine import TrackingEngine
from hand_mouse.gestures import GestureConfig, GestureStateMachine, MouseEvent, pinch_thresholds
from hand_mouse.landmarks import (
    INDEX_TIP,
    MIDDLE_TIP,
    THUMB_TIP,
    hand_ready_for_click,
    is_closed_fist,
    is_resting_hand,
    pinch_ratio,
)
from hand_mouse.mouse_backend import NullMouseBackend
from hand_mouse.tracker import HandTracker
from tests.helpers import make_fist, make_hand, make_resting_hand, scale_hand


OS_ACTIONS = {"move", "click", "down", "wheel"}


def _prod_machine() -> GestureStateMachine:
    on, off = pinch_thresholds(0.55)
    return GestureStateMachine(GestureConfig(pinch_on=on, pinch_off=off))


def _open_after_grace(sm: GestureStateMachine, hand, start: float = 0.0) -> float:
    sm.update(start, hand, paused=False)
    settled = start + 0.32
    sm.update(settled, hand, paused=False)
    return settled


def _confirm_pinch(sm: GestureStateMachine, hand, start: float) -> float:
    sm.update(start, hand, paused=False)
    sm.update(start + 0.04, hand, paused=False)
    sm.update(start + 0.08, hand, paused=False)
    return start + 0.08


def _os_actions(mouse: NullMouseBackend) -> list[tuple]:
    return [item for item in mouse.history if item and item[0] in OS_ACTIONS]


def test_startup_and_paused_engine_never_moves_or_clicks():
    mouse = NullMouseBackend()
    engine = TrackingEngine(AppConfig(start_paused=False), demo=True, mouse=mouse)
    assert engine.paused
    for i in range(90):
        engine._step(i / 30.0)
    assert engine.paused
    assert _os_actions(mouse) == []
    engine.set_paused(True)
    for i in range(90, 150):
        engine._step(i / 30.0)
    assert _os_actions(mouse) == []


def test_unpausing_link_moves_the_cursor_immediately():
    mouse = NullMouseBackend()
    engine = TrackingEngine(AppConfig(), demo=True, mouse=mouse)
    engine._step(0.0)
    assert _os_actions(mouse) == []
    engine.set_paused(False)
    engine._step(0.04)
    moves = [item for item in mouse.history if item and item[0] == "move"]
    assert moves
    first = moves[-1]
    engine._step(0.20)
    later = [item for item in mouse.history if item and item[0] == "move"]
    assert later[-1] != first


def test_link_enable_is_required_before_demo_can_click():
    mouse = NullMouseBackend()
    engine = TrackingEngine(AppConfig(), demo=True, mouse=mouse)
    for i in range(40):
        engine._step(i / 30.0)
    assert _os_actions(mouse) == []
    engine.set_paused(False)
    clicked = False
    moved = False
    for i in range(40, 220):
        engine._step(i / 30.0)
        actions = _os_actions(mouse)
        moved = moved or any(item[0] == "move" for item in actions)
        clicked = clicked or any(item[0] in {"click", "down"} for item in actions)
    assert moved
    assert clicked


def test_far_small_open_hand_does_not_false_click():
    sm = _prod_machine()
    open_hand = scale_hand(make_hand(left_gap=0.90), 0.3)
    assert pinch_ratio(open_hand, THUMB_TIP, INDEX_TIP) > 0.50
    start = _open_after_grace(sm, open_hand)
    events = []
    for i in range(8):
        result = sm.update(start + 0.04 * (i + 1), open_hand, paused=False)
        events.extend(result.events)
        assert not result.left_pinch
        assert not result.right_pinch
    assert MouseEvent.LEFT_CLICK not in events
    assert MouseEvent.RIGHT_CLICK not in events


def test_far_small_deliberate_pinch_still_clicks():
    sm = _prod_machine()
    open_hand = scale_hand(make_hand(left_gap=0.90), 0.3)
    pinched = scale_hand(make_hand(left_gap=0.16), 0.3)
    start = _open_after_grace(sm, open_hand)
    held_at = _confirm_pinch(sm, pinched, start + 0.04)
    released = sm.update(held_at + 0.06, open_hand, paused=False)
    assert MouseEvent.LEFT_CLICK in released.events


def test_closed_fist_does_not_left_or_right_click():
    fist = make_fist()
    assert is_closed_fist(fist)
    assert not hand_ready_for_click(fist)
    sm = _prod_machine()
    open_hand = make_hand(left_gap=0.90, right_gap=1.10)
    start = _open_after_grace(sm, open_hand)
    events = []
    t = start + 0.04
    for _ in range(6):
        result = sm.update(t, fist, paused=False)
        events.extend(result.events)
        t += 0.04
    opened = sm.update(t, open_hand, paused=False)
    events.extend(opened.events)
    assert MouseEvent.LEFT_CLICK not in events
    assert MouseEvent.RIGHT_CLICK not in events
    assert MouseEvent.LEFT_DOWN not in events


def test_resting_hand_does_not_left_or_right_click():
    resting = make_resting_hand()
    assert is_resting_hand(resting)
    sm = _prod_machine()
    open_hand = make_hand(left_gap=0.95, right_gap=1.10)
    start = _open_after_grace(sm, open_hand)
    events = []
    t = start + 0.04
    for _ in range(6):
        result = sm.update(t, resting, paused=False)
        events.extend(result.events)
        t += 0.04
    opened = sm.update(t, open_hand, paused=False)
    events.extend(opened.events)
    assert MouseEvent.LEFT_CLICK not in events
    assert MouseEvent.RIGHT_CLICK not in events


def test_single_frame_glitch_does_not_click():
    sm = _prod_machine()
    open_hand = make_hand(left_gap=0.90)
    pinched = make_hand(left_gap=0.12)
    start = _open_after_grace(sm, open_hand)
    sm.update(start + 0.033, pinched, paused=False)
    released = sm.update(start + 0.066, open_hand, paused=False)
    assert MouseEvent.LEFT_CLICK not in released.events
    assert MouseEvent.RIGHT_CLICK not in released.events
    assert not released.left_pinch


def test_newly_entered_hand_within_grace_does_not_click():
    sm = _prod_machine()
    pinched = make_hand(left_gap=0.12)
    open_hand = make_hand(left_gap=0.90)
    sm.update(0.00, pinched, paused=False)
    sm.update(0.08, pinched, paused=False)
    sm.update(0.16, pinched, paused=False)
    released = sm.update(0.22, open_hand, paused=False)
    events = released.events
    assert MouseEvent.LEFT_CLICK not in events
    # Even after the grace window, a hand that entered pinched must open first.
    sm.update(0.40, pinched, paused=False)
    sm.update(0.44, pinched, paused=False)
    sm.update(0.48, pinched, paused=False)
    still = sm.update(0.54, open_hand, paused=False)
    assert MouseEvent.LEFT_CLICK not in still.events


def test_deliberate_pinch_clicks_drags_and_double_clicks():
    sm = _prod_machine()
    open_hand = make_hand(left_gap=0.90)
    pinched = make_hand(left_gap=0.16)
    start = _open_after_grace(sm, open_hand)

    held_at = _confirm_pinch(sm, pinched, start + 0.04)
    clicked = sm.update(held_at + 0.06, open_hand, paused=False)
    assert MouseEvent.LEFT_CLICK in clicked.events

    sm.update(held_at + 0.16, open_hand, paused=False)
    drag_start = held_at + 0.20
    _confirm_pinch(sm, pinched, drag_start)
    dragging = sm.update(drag_start + 0.22, pinched, paused=False)
    assert dragging.dragging
    assert MouseEvent.LEFT_DOWN in dragging.events
    dropped = sm.update(drag_start + 0.28, open_hand, paused=False)
    assert MouseEvent.LEFT_UP in dropped.events

    sm.update(drag_start + 0.40, open_hand, paused=False)
    first_hold = _confirm_pinch(sm, pinched, drag_start + 0.44)
    first = sm.update(first_hold + 0.05, open_hand, paused=False)
    assert MouseEvent.LEFT_CLICK in first.events
    sm.update(first_hold + 0.14, open_hand, paused=False)
    second_hold = _confirm_pinch(sm, pinched, first_hold + 0.18)
    second = sm.update(second_hold + 0.05, open_hand, paused=False)
    assert MouseEvent.LEFT_CLICK in second.events
    assert MouseEvent.DOUBLE_CLICK in second.events


def test_right_pinch_still_works_when_deliberate():
    sm = _prod_machine()
    open_hand = make_hand(left_gap=0.95, right_gap=1.10)
    pinched = make_hand(left_gap=0.95, right_gap=0.14)
    start = _open_after_grace(sm, open_hand)
    held_at = _confirm_pinch(sm, pinched, start + 0.04)
    released = sm.update(held_at + 0.06, open_hand, paused=False)
    assert MouseEvent.RIGHT_CLICK in released.events
    assert MouseEvent.LEFT_CLICK not in released.events


def test_loose_middle_pinch_is_rejected_by_tighter_right_threshold():
    sm = _prod_machine()
    on, off = pinch_thresholds(0.55)
    open_hand = make_hand(left_gap=0.95, right_gap=1.10)
    # Closer than the old shared threshold, but not a deliberate middle pinch.
    loose = make_hand(left_gap=0.95, right_gap=min(on - 0.02, 0.34))
    assert pinch_ratio(loose, THUMB_TIP, MIDDLE_TIP) < on
    assert pinch_ratio(loose, THUMB_TIP, MIDDLE_TIP) > sm.config.right_pinch_on()
    start = _open_after_grace(sm, open_hand)
    _confirm_pinch(sm, loose, start + 0.04)
    released = sm.update(start + 0.20, open_hand, paused=False)
    assert MouseEvent.RIGHT_CLICK not in released.events
    _ = off


def test_overlay_guard_blocks_os_clicks_under_the_menu():
    mouse = NullMouseBackend()
    engine = TrackingEngine(AppConfig(), demo=True, mouse=mouse)
    engine.set_paused(False)
    engine.set_overlay_guard((-10000, -10000, 40000, 40000))
    for i in range(220):
        engine._step(i / 30.0)
    assert not any(item[0] in {"click", "down"} for item in mouse.history)


def test_tracker_confidence_rejects_weak_detections():
    import inspect

    body = inspect.getsource(HandTracker.__init__)
    assert "min_hand_detection_confidence=0.61" in body
    assert "min_hand_presence_confidence=0.61" in body
    assert "min_tracking_confidence=0.61" in body
