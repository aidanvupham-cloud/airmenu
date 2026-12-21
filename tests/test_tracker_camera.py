from hand_mouse.camera import Camera, camera_backends
from hand_mouse.tracker import TRACKING_CONFIDENCE, next_video_timestamp_ms


def test_tracker_confidence_restored_to_v1_level():
    assert TRACKING_CONFIDENCE == 0.55


def test_mediapipe_video_timestamps_are_strictly_increasing():
    last = -1
    stamps = []
    for now in (1.000, 1.000, 1.0004, 1.001, 0.5, 1.002):
        last = next_video_timestamp_ms(last, now_s=now)
        stamps.append(last)
    assert stamps == sorted(stamps)
    assert all(stamps[i] < stamps[i + 1] for i in range(len(stamps) - 1))
    assert stamps[0] == 1000
    assert stamps[1] == 1001


def test_camera_backends_prefer_directshow_on_windows(monkeypatch):
    import sys

    monkeypatch.setattr(sys, "platform", "win32")
    backends = camera_backends()
    import cv2

    assert backends[0] == cv2.CAP_DSHOW
    assert cv2.CAP_ANY in backends


def test_camera_read_recovers_after_failed_grabs(monkeypatch):
    frames = {"n": 0}

    class FakeCapture:
        def __init__(self) -> None:
            self.opened = True

        def isOpened(self):
            return self.opened

        def set(self, *_args):
            return True

        def read(self):
            frames["n"] += 1
            if frames["n"] < 3:
                return False, None
            return True, object()

        def release(self):
            self.opened = False

    camera = Camera(0)
    camera._capture = FakeCapture()
    monkeypatch.setattr(camera, "open", lambda: setattr(camera, "_capture", FakeCapture()))
    frame = camera.read()
    assert frame is not None
