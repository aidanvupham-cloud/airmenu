"""Capture / track / control loop shared by the desktop UI and tests."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import cv2

from hand_mouse.camera import Camera
from hand_mouse.config import AppConfig, default_model_path
from hand_mouse.demo_hand import DemoHandSource
from hand_mouse.gestures import (
    GestureConfig,
    GestureStateMachine,
    GestureStatus,
    MouseEvent,
    pinch_thresholds,
)
from hand_mouse.landmarks import Landmark, pointer_point
from hand_mouse.mapping import map_to_screen
from hand_mouse.model_download import ensure_model
from hand_mouse.mouse_backend import MouseBackend, create_mouse_backend
from hand_mouse.overlay import draw_preview
from hand_mouse.smoothing import CursorSmoother
from hand_mouse.tracker import HandTracker


@dataclass
class PreviewState:
    frame_bgr: np.ndarray | None = None
    fps: float = 0.0
    status: str = GestureStatus.PAUSED.value
    model_status: str = "Idle"
    error: str | None = None
    hand_present: bool = False
    left_pinch: bool = False
    right_pinch: bool = False
    cursor: tuple[int, int] | None = None
    demo: bool = False
    events: list[str] = field(default_factory=list)


class TrackingEngine:
    def __init__(
        self,
        config: AppConfig,
        *,
        demo: bool = False,
        mouse: MouseBackend | None = None,
        model_path: Path | None = None,
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        self.config = config
        self.demo = demo
        self.mouse = mouse or create_mouse_backend(demo=demo)
        self.model_path = Path(model_path) if model_path is not None else default_model_path()
        self._on_status = on_status
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._paused = True
        self._preview = PreviewState(demo=demo, status=GestureStatus.PAUSED.value)
        self._camera: Camera | None = None
        self._tracker: HandTracker | None = None
        self._demo_source = DemoHandSource()
        width, height = self.mouse.screen_size()
        self._smoother = CursorSmoother(
            smoothing=config.smoothing,
            dead_zone_px=config.dead_zone_pixels(width),
        )
        on, off = pinch_thresholds(config.pinch_sensitivity)
        self._gestures = GestureStateMachine(GestureConfig(pinch_on=on, pinch_off=off))
        self._fps = 0.0
        self._last_frame_time: float | None = None
        self._screen = (width, height)

    @property
    def paused(self) -> bool:
        return self._paused

    def snapshot(self) -> PreviewState:
        with self._lock:
            preview = self._preview
            frame = None if preview.frame_bgr is None else preview.frame_bgr.copy()
            return PreviewState(
                frame_bgr=frame,
                fps=preview.fps,
                status=preview.status,
                model_status=preview.model_status,
                error=preview.error,
                hand_present=preview.hand_present,
                left_pinch=preview.left_pinch,
                right_pinch=preview.right_pinch,
                cursor=preview.cursor,
                demo=preview.demo,
                events=list(preview.events),
            )

    def update_config(self, config: AppConfig) -> None:
        with self._lock:
            camera_changed = config.camera_index != self.config.camera_index
            self.config = config
            width, _height = self._screen
            self._smoother.set_smoothing(config.smoothing)
            self._smoother.set_dead_zone(config.dead_zone_pixels(width))
            on, off = pinch_thresholds(config.pinch_sensitivity)
            self._gestures.configure(GestureConfig(pinch_on=on, pinch_off=off))
        if camera_changed and not self.demo and self._thread and self._thread.is_alive():
            self._reopen_camera()

    def set_paused(self, paused: bool) -> None:
        self._paused = bool(paused)
        if self._paused:
            self.mouse.release_all()
            self._smoother.reset()

    def toggle_paused(self) -> None:
        self.set_paused(not self._paused)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="hand-mouse-engine", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.5)
            self._thread = None
        self.mouse.release_all()
        self._close_devices()

    def _run(self) -> None:
        try:
            if not self.demo:
                self._set_model_status("Preparing hand tracking model…")
                ensure_model(self.model_path, progress=self._on_model_progress)
                self._tracker = HandTracker(self.model_path)
                self._set_model_status("Hand tracking model ready")
                self._open_camera()
            else:
                self._set_model_status("Demo feed — synthetic hand")

            while not self._stop.is_set():
                started = time.perf_counter()
                self._step(started)
                elapsed = time.perf_counter() - started
                time.sleep(max(0.0, (1.0 / 30.0) - elapsed))
        except Exception as exc:
            self.mouse.release_all()
            with self._lock:
                self._preview.error = str(exc)
                self._preview.model_status = "Error"
                self._preview.status = GestureStatus.PAUSED.value
        finally:
            self.mouse.release_all()
            self._close_devices()

    def _step(self, timestamp: float) -> None:
        config = self.config
        if self.demo:
            sample = self._demo_source.read(timestamp)
            frame = sample.frame_bgr
            landmarks = sample.landmarks
        else:
            assert self._camera is not None
            frame = self._camera.read()
            landmarks = None

        if config.mirror:
            frame = cv2.flip(frame, 1)
            if landmarks is not None:
                landmarks = [Landmark(x=1.0 - lm.x, y=lm.y, z=lm.z) for lm in landmarks]

        if not self.demo:
            assert self._tracker is not None
            landmarks = self._tracker.detect(frame, timestamp)

        gesture = self._gestures.update(timestamp, landmarks, paused=self._paused)
        cursor = self._apply_control(timestamp, landmarks, gesture, config)
        self._dispatch(gesture.events)

        preview = draw_preview(
            frame,
            landmarks,
            margin=config.active_zone_margin,
            left_pinch=gesture.left_pinch,
            right_pinch=gesture.right_pinch,
            fps=self._update_fps(timestamp),
            status=gesture.status.value,
        )
        with self._lock:
            self._preview = PreviewState(
                frame_bgr=preview,
                fps=self._fps,
                status=gesture.status.value,
                model_status=self._preview.model_status,
                error=None,
                hand_present=gesture.hand_present,
                left_pinch=gesture.left_pinch,
                right_pinch=gesture.right_pinch,
                cursor=cursor,
                demo=self.demo,
                events=[event.value for event in gesture.events],
            )

    def _apply_control(self, timestamp, landmarks, gesture, config) -> tuple[int, int] | None:
        if self._paused or landmarks is None or not gesture.hand_present:
            return None
        nx, ny = pointer_point(landmarks, pinching=gesture.left_pinch or gesture.right_pinch)
        # Frame is already mirrored when the setting is on, so mapping stays unmirrored.
        width, height = self.mouse.screen_size()
        self._screen = (width, height)
        px, py = map_to_screen(
            nx,
            ny,
            margin=config.active_zone_margin,
            mirror=False,
            screen_width=width,
            screen_height=height,
        )
        sx, sy = self._smoother.update(float(px), float(py), timestamp)
        cursor = (int(round(sx)), int(round(sy)))
        if not gesture.cursor_frozen:
            self.mouse.move(*cursor)
        return cursor

    def _dispatch(self, events: list[MouseEvent]) -> None:
        for event in events:
            if event is MouseEvent.LEFT_DOWN:
                self.mouse.button_down("left")
            elif event is MouseEvent.LEFT_UP:
                self.mouse.button_up("left")
            elif event is MouseEvent.LEFT_CLICK:
                self.mouse.click("left")
            elif event is MouseEvent.RIGHT_CLICK:
                self.mouse.click("right")
            elif event is MouseEvent.RELEASE_ALL:
                self.mouse.release_all()
            # DOUBLE_CLICK is a status marker; the second LEFT_CLICK already fired.

    def _update_fps(self, timestamp: float) -> float:
        if self._last_frame_time is not None:
            dt = timestamp - self._last_frame_time
            if dt > 1e-6:
                instant = 1.0 / dt
                self._fps = instant if self._fps <= 0 else (self._fps * 0.85 + instant * 0.15)
        self._last_frame_time = timestamp
        return self._fps

    def _open_camera(self) -> None:
        self._camera = Camera(self.config.camera_index)
        self._camera.open()

    def _reopen_camera(self) -> None:
        try:
            if self._camera is not None:
                self._camera.close()
            self._open_camera()
        except Exception as exc:
            with self._lock:
                self._preview.error = str(exc)

    def _close_devices(self) -> None:
        if self._camera is not None:
            self._camera.close()
            self._camera = None
        if self._tracker is not None:
            self._tracker.close()
            self._tracker = None

    def _on_model_progress(self, message: str, _fraction: float) -> None:
        self._set_model_status(message)

    def _set_model_status(self, message: str) -> None:
        with self._lock:
            self._preview.model_status = message
        if self._on_status:
            self._on_status(message)
