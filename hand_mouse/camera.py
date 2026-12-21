"""Webcam capture and camera enumeration."""

from __future__ import annotations

import sys
import time
from typing import Any

import cv2


def camera_backends() -> tuple[int, ...]:
    """Windows prefers DirectShow, then Media Foundation, then any backend."""
    if sys.platform == "win32":
        backends = [cv2.CAP_DSHOW]
        msmf = getattr(cv2, "CAP_MSMF", None)
        if msmf is not None:
            backends.append(int(msmf))
        backends.append(cv2.CAP_ANY)
        # Preserve order while dropping duplicates.
        unique: list[int] = []
        for backend in backends:
            if backend not in unique:
                unique.append(int(backend))
        return tuple(unique)
    return (cv2.CAP_ANY,)


def _configure_capture(capture: Any, width: int, height: int) -> None:
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    capture.set(cv2.CAP_PROP_FPS, 30)
    capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)


def list_cameras(max_index: int = 6, *, skip_index: int | None = None) -> list[int]:
    """Enumerate cameras without stealing a device the tracker already holds."""
    found: list[int] = []
    backends = camera_backends()
    for index in range(max_index):
        if skip_index is not None and index == int(skip_index):
            found.append(index)
            continue
        opened = False
        for backend in backends:
            capture = cv2.VideoCapture(index, backend)
            try:
                if capture is not None and capture.isOpened():
                    ok, _frame = capture.read()
                    if ok:
                        found.append(index)
                        opened = True
                        break
            finally:
                if capture is not None:
                    capture.release()
        if opened:
            continue
    return found


class Camera:
    def __init__(self, index: int = 0, width: int = 640, height: int = 480) -> None:
        self.index = int(index)
        self.width = width
        self.height = height
        self._capture: Any = None
        self.backend: int | None = None
        self._fail_streak = 0

    def open(self) -> None:
        self.close()
        last_error = f"Could not open camera {self.index}."
        for backend in camera_backends():
            capture = cv2.VideoCapture(self.index, backend)
            if capture is None or not capture.isOpened():
                if capture is not None:
                    capture.release()
                continue
            _configure_capture(capture, self.width, self.height)
            ok, frame = capture.read()
            if not ok or frame is None:
                capture.release()
                last_error = f"Camera {self.index} opened with backend {backend} but returned no frame."
                continue
            self._capture = capture
            self.backend = int(backend)
            self._fail_streak = 0
            return
        raise RuntimeError(last_error)

    def read(self):
        last_error = "Camera is not open."
        for _attempt in range(4):
            if self._capture is None:
                try:
                    self.open()
                except Exception as exc:
                    last_error = str(exc)
                    time.sleep(0.03)
                    continue
            ok, frame = self._capture.read()
            if ok and frame is not None:
                self._fail_streak = 0
                return frame
            self._fail_streak += 1
            last_error = "Camera frame grab failed."
            try:
                self.open()
            except Exception as exc:
                last_error = str(exc)
                time.sleep(0.03)
        raise RuntimeError(last_error)

    def close(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None
