from hand_mouse.demo_hand import DemoHandSource
from hand_mouse.gestures import GestureConfig, GestureStateMachine, MouseEvent, pinch_thresholds
from hand_mouse.landmarks import INDEX_TIP, MIDDLE_TIP, RING_TIP, THUMB_TIP, pinch_ratio, pointing_pose


def test_demo_source_emits_a_full_hand_and_frame():
    source = DemoHandSource()
    sample = source.read(0.0)
    assert sample.frame_bgr.shape == (480, 640, 3)
    assert len(sample.landmarks) == 21


def test_demo_pinch_cycle_crosses_click_thresholds():
    source = DemoHandSource()
    on, _off = pinch_thresholds(0.55)
    left_seen = False
    right_seen = False
    for i in range(210):
        sample = source.read(i / 30.0)
        left = pinch_ratio(sample.landmarks, THUMB_TIP, INDEX_TIP)
        drag = pinch_ratio(sample.landmarks, THUMB_TIP, MIDDLE_TIP)
        right = pinch_ratio(sample.landmarks, THUMB_TIP, RING_TIP)
        left_seen = left_seen or left < on
        right_seen = right_seen or drag < on or right < on
        if sample.timestamp < 1.2:
            assert pointing_pose(sample.landmarks)
    assert left_seen
    assert right_seen


def test_demo_gestures_can_click_without_a_camera():
    source = DemoHandSource()
    on, off = pinch_thresholds(0.55)
    sm = GestureStateMachine(GestureConfig(pinch_on=on, pinch_off=off, hold_to_drag_s=0.18))
    events = []
    for i in range(200):
        sample = source.read(i / 30.0)
        result = sm.update(sample.timestamp, sample.landmarks, paused=False)
        events.extend(result.events)
    assert MouseEvent.LEFT_CLICK in events or MouseEvent.LEFT_DOWN in events
