from hand_mouse.cursor_lock import PinchLock, approach_threshold
from hand_mouse.landmarks import ANCHOR_INDEX, ANCHOR_PALM, INDEX_TIP, palm_center, pointer_point
from tests.helpers import make_hand


def _curl_index_into_pinch(hand):
    """Bend the index finger down toward the thumb without moving the palm."""
    curled = list(hand)
    thumb = curled[4]
    curled[6] = type(thumb)(curled[6].x, curled[6].y + 0.04)
    curled[7] = type(thumb)(curled[7].x + 0.02, curled[7].y + 0.10)
    # Index tip drops toward the thumb — the motion that used to yank the cursor down.
    curled[8] = type(thumb)(thumb.x - 0.01, open_tip_y(hand) + 0.16)
    return curled


def open_tip_y(hand) -> float:
    return hand[8].y


def test_palm_anchor_stays_put_when_index_curls_to_pinch():
    open_hand = make_hand(left_gap=0.90)
    pinched = _curl_index_into_pinch(open_hand)
    open_palm = pointer_point(open_hand, anchor_mode=ANCHOR_PALM)
    pinch_palm = pointer_point(pinched, anchor_mode=ANCHOR_PALM)
    open_tip = pointer_point(open_hand, anchor_mode=ANCHOR_INDEX)
    pinch_tip = pointer_point(pinched, anchor_mode=ANCHOR_INDEX)

    palm_drop = pinch_palm[1] - open_palm[1]
    tip_drop = pinch_tip[1] - open_tip[1]
    assert abs(palm_drop) < 0.01
    assert tip_drop > 0.12
    assert abs(pinch_palm[0] - open_palm[0]) < 0.01


def test_palm_center_uses_stable_knuckles():
    hand = make_hand()
    x, y = palm_center(hand)
    assert 0.40 < x < 0.60
    assert 0.60 < y < 0.85
    assert hand[INDEX_TIP].y < y


def test_approach_threshold_is_wider_than_click_trigger():
    assert approach_threshold(0.36) > 0.36


def test_pre_pinch_lock_freezes_cursor_during_approach_and_click():
    lock = PinchLock(drag_radius_px=20)
    first = lock.update(400, 300, enabled=True, approaching=True, pinching=False, dragging=False)
    assert first.locked
    held = lock.update(418, 340, enabled=True, approaching=True, pinching=True, dragging=False)
    assert held.locked
    assert held.x == 400
    assert held.y == 300
    released = lock.update(430, 350, enabled=True, approaching=False, pinching=False, dragging=False)
    assert not released.locked
    assert released.x == 430


def test_drag_unlocks_after_stable_anchor_moves_past_radius():
    lock = PinchLock(drag_radius_px=20)
    lock.update(200, 200, enabled=True, approaching=True, pinching=True, dragging=False)
    still = lock.update(208, 204, enabled=True, approaching=True, pinching=True, dragging=True)
    assert still.locked
    assert still.x == 200
    moved = lock.update(240, 200, enabled=True, approaching=True, pinching=True, dragging=True)
    assert not moved.locked
    assert moved.x == 240


def test_disabled_pinch_lock_never_freezes():
    lock = PinchLock()
    result = lock.update(10, 12, enabled=False, approaching=True, pinching=True, dragging=False)
    assert not result.locked
    assert (result.x, result.y) == (10, 12)
