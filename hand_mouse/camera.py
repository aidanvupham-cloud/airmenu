"""Webcam capture and camera enumeration."""

from __future__ import annotations

import sys
from typing import Any

import cv2


def list_cameras(max_index: int = 6) -> list[int]:
    found: list[int] = []
    backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
    for index in range(max_index):
        capture = cv2.VideoCapture(index, backend)
        try:
            if capture is not None and capture.isOpened():
                ok, _frame = capture.read()
                if ok:
                    found.append(index)
        finally:
            if capture is not None:
                capture.release()
    return found


class Camera:
    def __init__(self, index: int = 0, width: int = 640, height: int = 480) -> None:
        self.index = int(index)
        self.width = width
        self.height = height
        self._capture: Any = None

    def open(self) -> None:
        self.close()
        backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        capture = cv2.VideoCapture(self.index, backend)
        if not capture.isOpened():
            capture.release()
            raise RuntimeError(f"Could not open camera {self.index}.")
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        capture.set(cv2.CAP_PROP_FPS, 30)
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self._capture = capture

    def read(self):
        if self._capture is None:
            raise RuntimeError("Camera is not open.")
        ok, frame = self._capture.read()
        if not ok or frame is None:
            raise RuntimeError("Camera frame grab failed.")
        return frame

    def close(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None
