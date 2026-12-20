from hand_mouse.gestures import (
    GestureConfig,
    GestureStateMachine,
    GestureStatus,
    MouseEvent,
    pinch_thresholds,
)
from tests.helpers import make_hand


def _machine() -> GestureStateMachine:
    return GestureStateMachine(
        GestureConfig(
            pinch_on=0.36,
            pinch_off=0.50,
            hold_to_drag_s=0.18,
            double_click_window_s=0.40,
            min_pinch_s=0.065,
            min_pinch_frames=3,
            lost_hand_release_s=0.08,
            click_flash_s=0.15,
            grace_s=0.0,
            refractory_s=0.08,
        )
    )


def _arm(sm: GestureStateMachine, open_hand) -> None:
    sm.update(0.00, open_hand, paused=False)


def test_short_index_pinch_emits_left_click():
    sm = _machine()
    open_hand = make_hand(left_gap=0.90)
    pinched = make_hand(left_gap=0.18)
    _arm(sm, open_hand)
    sm.update(0.04, pinched, paused=False)
    sm.update(0.08, pinched, paused=False)
    start = sm.update(0.12, pinched, paused=False)
    assert start.left_pinch
    assert MouseEvent.LEFT_CLICK not in start.events
    released = sm.update(0.18, open_hand, paused=False)
    assert MouseEvent.LEFT_CLICK in released.events
    assert released.status in {GestureStatus.LEFT_CLICK, GestureStatus.TRACKING}


def test_held_pinch_starts_drag_and_releases_cleanly():
    sm = _machine()
    open_hand = make_hand(left_gap=0.90)
    pinched = make_hand(left_gap=0.16)
    _arm(sm, open_hand)
    sm.update(0.02, pinched, paused=False)
    sm.update(0.06, pinched, paused=False)
    sm.update(0.10, pinched, paused=False)
    dragging = sm.update(0.24, pinched, paused=False)
    assert dragging.dragging
    assert dragging.status is GestureStatus.DRAGGING
    assert MouseEvent.LEFT_DOWN in dragging.events
    released = sm.update(0.30, open_hand, paused=False)
    assert not released.dragging
    assert MouseEvent.LEFT_UP in released.events
    assert MouseEvent.LEFT_CLICK not in released.events


def test_quick_double_pinch_emits_double_click():
    sm = _machine()
    open_hand = make_hand(left_gap=0.90)
    pinched = make_hand(left_gap=0.16)
    _arm(sm, open_hand)
    sm.update(0.03, pinched, paused=False)
    sm.update(0.07, pinched, paused=False)
    sm.update(0.11, pinched, paused=False)
    first = sm.update(0.16, open_hand, paused=False)
    assert MouseEvent.LEFT_CLICK in first.events
    sm.update(0.22, open_hand, paused=False)
    sm.update(0.26, pinched, paused=False)
    sm.update(0.30, pinched, paused=False)
    sm.update(0.34, pinched, paused=False)
    second = sm.update(0.40, open_hand, paused=False)
    assert MouseEvent.LEFT_CLICK in second.events
    assert MouseEvent.DOUBLE_CLICK in second.events
    assert second.status is GestureStatus.DOUBLE_CLICK


def test_middle_pinch_emits_right_click():
    sm = _machine()
    open_hand = make_hand(left_gap=0.95, right_gap=1.10)
    pinched = make_hand(left_gap=0.95, right_gap=0.16)
    _arm(sm, open_hand)
    sm.update(0.04, pinched, paused=False)
    sm.update(0.08, pinched, paused=False)
    held = sm.update(0.12, pinched, paused=False)
    assert held.right_pinch
    assert not held.left_pinch
    released = sm.update(0.18, open_hand, paused=False)
    assert MouseEvent.RIGHT_CLICK in released.events
    assert MouseEvent.LEFT_CLICK not in released.events


def test_hysteresis_prevents_pinch_chatter():
    sm = _machine()
    open_hand = make_hand(left_gap=0.90)
    pinched = make_hand(left_gap=0.20)
    # Between pinch_on (0.36) and pinch_off (0.50): should stay pinched.
    sticky = make_hand(left_gap=0.44)
    _arm(sm, open_hand)
    sm.update(0.04, pinched, paused=False)
    sm.update(0.08, pinched, paused=False)
    sm.update(0.12, pinched, paused=False)
    mid = sm.update(0.16, sticky, paused=False)
    assert mid.left_pinch
    assert MouseEvent.LEFT_CLICK not in mid.events
    released = sm.update(0.22, open_hand, paused=False)
    assert MouseEvent.LEFT_CLICK in released.events


def test_brief_glitch_is_debounced():
    sm = _machine()
    open_hand = make_hand(left_gap=0.90)
    pinched = make_hand(left_gap=0.16)
    _arm(sm, open_hand)
    sm.update(0.010, pinched, paused=False)
    released = sm.update(0.020, open_hand, paused=False)
    assert MouseEvent.LEFT_CLICK not in released.events
    assert MouseEvent.LEFT_DOWN not in released.events


def test_hand_leaving_frame_releases_drag():
    sm = _machine()
    open_hand = make_hand(left_gap=0.90)
    pinched = make_hand(left_gap=0.16)
    _arm(sm, open_hand)
    sm.update(0.02, pinched, paused=False)
    sm.update(0.06, pinched, paused=False)
    sm.update(0.10, pinched, paused=False)
    dragging = sm.update(0.22, pinched, paused=False)
    assert dragging.dragging
    sm.update(0.30, None, paused=False)
    lost = sm.update(0.42, None, paused=False)
    assert MouseEvent.LEFT_UP in lost.events
    assert MouseEvent.RELEASE_ALL in lost.events
    assert not lost.dragging
    assert lost.status is GestureStatus.NO_HAND


def test_pause_releases_held_button():
    sm = _machine()
    open_hand = make_hand(left_gap=0.90)
    pinched = make_hand(left_gap=0.16)
    _arm(sm, open_hand)
    sm.update(0.02, pinched, paused=False)
    sm.update(0.06, pinched, paused=False)
    sm.update(0.10, pinched, paused=False)
    sm.update(0.22, pinched, paused=False)
    paused = sm.update(0.24, pinched, paused=True)
    assert paused.status is GestureStatus.PAUSED
    assert MouseEvent.LEFT_UP in paused.events
    assert MouseEvent.RELEASE_ALL in paused.events


def test_higher_sensitivity_raises_pinch_threshold():
    low_on, low_off = pinch_thresholds(0.0)
    high_on, high_off = pinch_thresholds(1.0)
    assert high_on > low_on
    assert high_off > low_off
    assert low_off > low_on
