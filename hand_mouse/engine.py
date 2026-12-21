"""Capture / track / control loop shared by the desktop UI and tests."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from hand_mouse.camera import Camera
from hand_mouse.config import AppConfig, default_model_path
from hand_mouse.cursor_lock import PinchLock, approach_threshold
from hand_mouse.demo_hand import DemoHandSource
from hand_mouse.gestures import (
    GestureConfig,
    GestureStateMachine,
    GestureStatus,
    MouseEvent,
    pinch_thresholds,
)
from hand_mouse.landmarks import Landmark, pointer_point
from hand_mouse.mapping import map_normalized, snap_mapped_pixel
from hand_mouse.model_download import ensure_model
from hand_mouse.monitors import (
    MONITOR_EDGE_JUMP,
    MONITOR_LOCK,
    MONITOR_SPAN,
    EdgeJumpController,
    VirtualDesktop,
    detect_virtual_desktop,
    map_unit_to_desktop,
    map_unit_to_rect,
    monitor_center,
)
from hand_mouse.touch import SwipeDownSummon, TouchScrollController, gesture_readout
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
    dragging: bool = False
    approaching: bool = False
    pointing: bool = False
    cursor_can_move: bool = False
    cursor_locked: bool = False
    cursor: tuple[int, int] | None = None
    hud_cursor: tuple[float, float] | None = None
    landmarks: list[Landmark] | None = None
    pinch_percent: float = 0.0
    monitor_index: int = 1
    monitor_mode: str = MONITOR_EDGE_JUMP
    edge_charge: float = 0.0
    edge_direction: str | None = None
    desktop: VirtualDesktop | None = None
    os_paused: bool = True
    scrolling: bool = False
    scroll_wheel: int = 0
    swipe_summon: bool = False
    swipe_dismiss: bool = False
    gesture_label: str = "Show your hand"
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
        self._overlay_guard: tuple[int, int, int, int] | None = None
        if hasattr(self.mouse, "set_armed"):
            self.mouse.set_armed(False)
        self._preview = PreviewState(demo=demo, status=GestureStatus.PAUSED.value)
        self._camera: Camera | None = None
        self._tracker: HandTracker | None = None
        self._demo_source = DemoHandSource()
        self._desktop = self.mouse.virtual_desktop() if hasattr(self.mouse, "virtual_desktop") else detect_virtual_desktop(demo=demo)
        width = self._desktop.width
        self._smoother = CursorSmoother(
            smoothing=config.smoothing,
            dead_zone_px=config.dead_zone_pixels(width),
        )
        on, off = pinch_thresholds(config.pinch_sensitivity)
        self._gestures = GestureStateMachine(GestureConfig(pinch_on=on, pinch_off=off))
        self._pinch_lock = PinchLock()
        self._scroll = TouchScrollController()
        self._swipe = SwipeDownSummon()
        self._swipe_flash: tuple[str, float] | None = None
        self._edge_jump = EdgeJumpController()
        self._desktop_refresh_at = 0.0
        primary = self._desktop.primary_monitor()
        start_monitor = config.locked_monitor if config.locked_monitor else primary.index
        if start_monitor not in {monitor.index for monitor in self._desktop.monitors}:
            start_monitor = primary.index
        self._edge_jump.set_monitor(start_monitor)
        self._fps = 0.0
        self._last_frame_time: float | None = None
        self._parked_cursor: tuple[int, int] | None = None
        self._screen = (width, self._desktop.height)

    @property
    def paused(self) -> bool:
        return self._paused

    @property
    def desktop(self) -> VirtualDesktop:
        return self._desktop

    def snapshot(self) -> PreviewState:
        with self._lock:
            preview = self._preview
            frame = None if preview.frame_bgr is None else preview.frame_bgr.copy()
            landmarks = None if preview.landmarks is None else list(preview.landmarks)
            return PreviewState(
                frame_bgr=frame,
                fps=preview.fps,
                status=preview.status,
                model_status=preview.model_status,
                error=preview.error,
                hand_present=preview.hand_present,
                left_pinch=preview.left_pinch,
                right_pinch=preview.right_pinch,
                dragging=preview.dragging,
                approaching=preview.approaching,
                pointing=preview.pointing,
                cursor_can_move=preview.cursor_can_move,
                cursor_locked=preview.cursor_locked,
                cursor=preview.cursor,
                hud_cursor=preview.hud_cursor,
                landmarks=landmarks,
                pinch_percent=preview.pinch_percent,
                monitor_index=preview.monitor_index,
                monitor_mode=preview.monitor_mode,
                edge_charge=preview.edge_charge,
                edge_direction=preview.edge_direction,
                desktop=preview.desktop,
                os_paused=preview.os_paused,
                scrolling=preview.scrolling,
                scroll_wheel=preview.scroll_wheel,
                swipe_summon=preview.swipe_summon,
                swipe_dismiss=preview.swipe_dismiss,
                gesture_label=preview.gesture_label,
                demo=preview.demo,
                events=list(preview.events),
            )

    def update_config(self, config: AppConfig) -> None:
        with self._lock:
            camera_changed = config.camera_index != self.config.camera_index
            monitor_changed = (
                config.locked_monitor != self.config.locked_monitor
                or config.monitor_mode != self.config.monitor_mode
            )
            self.config = config
            width, _height = self._screen
            self._smoother.set_smoothing(config.smoothing)
            self._smoother.set_dead_zone(config.dead_zone_pixels(width))
            on, off = pinch_thresholds(config.pinch_sensitivity)
            self._gestures.configure(GestureConfig(pinch_on=on, pinch_off=off))
            if monitor_changed:
                self._edge_jump.set_monitor(config.locked_monitor)
        if camera_changed and not self.demo and self._thread and self._thread.is_alive():
            self._reopen_camera()

    def set_paused(self, paused: bool) -> None:
        self._paused = bool(paused)
        if hasattr(self.mouse, "set_armed"):
            self.mouse.set_armed(not self._paused)
        if self._paused:
            self.mouse.release_all()
            self._smoother.reset()
            self._pinch_lock.reset()
            self._gestures.reset()
        else:
            # Fresh settle after Link is enabled so a pinch held while paused
            # cannot click the moment OS control comes back.
            self._gestures.reset()

    def set_overlay_guard(self, rect: tuple[int, int, int, int] | None) -> None:
        with self._lock:
            self._overlay_guard = None if rect is None else tuple(int(v) for v in rect)

    def toggle_paused(self) -> None:
        self.set_paused(not self._paused)

    def set_monitor(self, index: int, *, warp: bool = True) -> None:
        self._edge_jump.set_monitor(index)
        self.config.locked_monitor = int(index)
        if warp:
            self.warp_to_monitor(index)

    def cycle_monitor(self) -> int:
        index = self._edge_jump.cycle(self._desktop)
        self.config.locked_monitor = index
        self.warp_to_monitor(index)
        return index

    def warp_to_monitor(self, index: int) -> tuple[int, int]:
        monitor = self._desktop.monitor_by_index(index)
        point = monitor_center(monitor)
        self._smoother.reset()
        self._pinch_lock.reset()
        if not self._paused:
            self.mouse.move(*point)
        return point

    def refresh_desktop(self) -> VirtualDesktop:
        if hasattr(self.mouse, "virtual_desktop"):
            self._desktop = self.mouse.virtual_desktop()
        elif self.demo:
            self._desktop = detect_virtual_desktop(demo=True)
        self._screen = (self._desktop.width, self._desktop.height)
        return self._desktop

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
                started = time.monotonic()
                try:
                    self._step(started)
                except Exception as exc:
                    print(f"AirMenu tracking: {exc}", flush=True)
                    with self._lock:
                        self._preview.error = str(exc)
                    if not self.demo:
                        self._recover_camera()
                    time.sleep(0.04)
                    continue
                elapsed = time.monotonic() - started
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

        # OS mouse movement and clicks stay off until Link is enabled.
        if timestamp - self._desktop_refresh_at > 1.5:
            self.refresh_desktop()
            self._desktop_refresh_at = timestamp

        # Keep gesture HUD live while OS mouse is paused so the mini-screen
        # can show tracking, pinch, and swipe feedback. OS events stay gated.
        gesture = self._gestures.update(timestamp, landmarks, paused=False)

        scroll = self._scroll.update(
            landmarks,
            enabled=(
                config.touch_mode
                and config.scroll_enabled
                and not gesture.left_pinch
                and not gesture.right_pinch
            ),
        )
        swipe = self._swipe.update(timestamp, landmarks)
        if swipe.summoned:
            self._swipe_flash = ("Swipe Down -> Menu!", timestamp + 0.9)
        elif swipe.dismissed:
            self._swipe_flash = ("Swipe Up -> Hide", timestamp + 0.9)
        swipe_flash = None
        if self._swipe_flash is not None:
            if timestamp <= self._swipe_flash[1]:
                swipe_flash = self._swipe_flash[0]
            else:
                self._swipe_flash = None
        gesture_label = gesture_readout(
            hand_present=gesture.hand_present,
            left_pinch=gesture.left_pinch,
            right_pinch=gesture.right_pinch,
            dragging=gesture.dragging,
            scrolling=scroll.active,
            swipe_summon=swipe.summoned,
            swipe_dismiss=swipe.dismissed,
            swipe_flash=swipe_flash,
            pointing=gesture.pointing,
        )
        control = self._apply_control(timestamp, landmarks, gesture, config, scrolling=scroll.active)
        if not self._paused:
            blocked = self._overlay_blocks_os_clicks(control.get("cursor"))
            if blocked:
                pass
            elif scroll.active:
                if scroll.wheel:
                    self.mouse.wheel(scroll.wheel)
            else:
                self._dispatch(gesture.events)

        preview = draw_preview(
            frame,
            landmarks,
            margin=config.active_zone_margin,
            left_pinch=gesture.left_pinch,
            right_pinch=gesture.right_pinch,
            fps=self._update_fps(timestamp),
            status=gesture.status.value,
            cursor_locked=control["locked"],
            pinch_percent=control["pinch_percent"],
            anchor=control["anchor"],
        )
        status = GestureStatus.PAUSED.value if self._paused else gesture.status.value
        with self._lock:
            self._preview = PreviewState(
                frame_bgr=preview,
                fps=self._fps,
                status=status if self._paused else gesture.status.value,
                model_status=self._preview.model_status,
                error=None,
                hand_present=gesture.hand_present,
                left_pinch=gesture.left_pinch,
                right_pinch=gesture.right_pinch,
                dragging=gesture.dragging,
                approaching=gesture.approaching,
                pointing=gesture.pointing,
                cursor_can_move=gesture.cursor_can_move,
                cursor_locked=control["locked"],
                cursor=control["cursor"],
                hud_cursor=control["hud"],
                landmarks=landmarks,
                pinch_percent=control["pinch_percent"],
                monitor_index=control["monitor_index"],
                monitor_mode=config.monitor_mode,
                edge_charge=control["edge_charge"],
                edge_direction=control["edge_direction"],
                desktop=self._desktop,
                os_paused=self._paused,
                scrolling=scroll.active,
                scroll_wheel=scroll.wheel,
                swipe_summon=swipe.summoned,
                swipe_dismiss=swipe.dismissed,
                gesture_label=gesture_label,
                demo=self.demo,
                events=[event.value for event in gesture.events],
            )

    def _apply_control(self, timestamp, landmarks, gesture, config, scrolling: bool = False) -> dict:
        empty = {
            "cursor": None,
            "hud": None,
            "locked": False,
            "pinch_percent": 0.0,
            "anchor": None,
            "monitor_index": self._edge_jump.monitor_index,
            "edge_charge": 0.0,
            "edge_direction": None,
        }
        if landmarks is None or not gesture.hand_present:
            self._pinch_lock.reset()
            parked = dict(empty)
            parked["cursor"] = self._parked_cursor
            return parked

        nx, ny = pointer_point(landmarks, anchor_mode=config.anchor_mode)
        ux, uy = map_normalized(nx, ny, margin=config.active_zone_margin, mirror=False)
        pinch_percent = max(0.0, min(1.0, 1.0 - (gesture.left_ratio / max(approach_threshold(self._gestures.config.pinch_on), 1e-6))))

        mode = config.monitor_mode
        edge_charge = 0.0
        edge_direction = None
        jumped = False
        if mode == MONITOR_SPAN:
            px, py = map_unit_to_desktop(ux, uy, self._desktop)
            monitor_index = self._desktop.monitor_at(px, py).index
            px, py = snap_mapped_pixel(
                ux,
                uy,
                px,
                py,
                left=self._desktop.x,
                top=self._desktop.y,
                right=self._desktop.right,
                bottom=self._desktop.bottom,
            )
        else:
            if mode == MONITOR_LOCK:
                self._edge_jump.set_monitor(config.locked_monitor)
            jump = self._edge_jump.update(
                timestamp,
                ux,
                uy,
                self._desktop,
                enabled=(mode == MONITOR_EDGE_JUMP),
            )
            monitor = self._desktop.monitor_by_index(jump.monitor_index)
            px, py = jump.cursor if jump.cursor is not None else map_unit_to_rect(ux, uy, monitor)
            if not jump.jumped:
                px, py = snap_mapped_pixel(
                    ux,
                    uy,
                    px,
                    py,
                    left=monitor.x,
                    top=monitor.y,
                    right=monitor.right,
                    bottom=monitor.bottom,
                )
            monitor_index = jump.monitor_index
            edge_charge = jump.charge
            edge_direction = jump.direction
            jumped = bool(jump.jumped)
            if jump.jumped:
                config.locked_monitor = monitor_index
                self._smoother.reset()

        can_move = bool(gesture.cursor_can_move) and not scrolling
        if not can_move:
            parked = self._parked_cursor
            return {
                "cursor": parked,
                "hud": (ux, uy),
                "locked": False,
                "pinch_percent": pinch_percent,
                "anchor": (nx, ny),
                "monitor_index": monitor_index,
                "edge_charge": edge_charge,
                "edge_direction": edge_direction,
            }

        sx, sy = self._smoother.update(float(px), float(py), timestamp)
        if mode == MONITOR_SPAN:
            sx, sy = snap_mapped_pixel(
                ux,
                uy,
                sx,
                sy,
                left=self._desktop.x,
                top=self._desktop.y,
                right=self._desktop.right,
                bottom=self._desktop.bottom,
            )
        elif not jumped:
            monitor = self._desktop.monitor_by_index(monitor_index)
            sx, sy = snap_mapped_pixel(
                ux,
                uy,
                sx,
                sy,
                left=monitor.x,
                top=monitor.y,
                right=monitor.right,
                bottom=monitor.bottom,
            )
        lock = self._pinch_lock.update(
            sx,
            sy,
            enabled=config.pinch_lock,
            approaching=gesture.approaching,
            pinching=gesture.left_pinch or gesture.right_pinch,
            dragging=gesture.dragging,
        )
        cursor = (int(round(lock.x)), int(round(lock.y)))
        self._parked_cursor = cursor
        if scrolling:
            # Two-finger scroll locks pointer motion so the swipe stays clean.
            pass
        elif not self._paused:
            # LIVE / F8 arms the backend; pointing or dragging moves every frame.
            self.mouse.move(*cursor)

        return {
            "cursor": cursor,
            "hud": (ux, uy),
            "locked": lock.locked,
            "pinch_percent": pinch_percent,
            "anchor": (nx, ny),
            "monitor_index": monitor_index,
            "edge_charge": edge_charge,
            "edge_direction": edge_direction,
        }

    def _overlay_blocks_os_clicks(self, cursor: tuple[int, int] | None) -> bool:
        rect = self._overlay_guard
        if rect is None or cursor is None:
            return False
        x, y, width, height = rect
        return x <= cursor[0] < x + width and y <= cursor[1] < y + height

    def _dispatch(self, events: list[MouseEvent]) -> None:
        if self._paused:
            return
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

    def _recover_camera(self) -> None:
        try:
            if self._camera is None:
                self._open_camera()
            else:
                self._camera.open()
        except Exception as exc:
            print(f"AirMenu camera: reopen failed: {exc}", flush=True)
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
