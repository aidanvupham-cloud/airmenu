"""AirMenu — a transparent floating overlay for hand-tracked desktop control."""

from __future__ import annotations

import argparse
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, simpledialog

import cv2
from PIL import Image, ImageTk

from hand_mouse.apps import (
    AppActionLog,
    add_pinned_app,
    app_name_from_path,
    focus_window,
    launch_app,
    list_open_windows,
    remove_pinned_app,
)
from hand_mouse.camera import list_cameras
from hand_mouse.config import (
    ANCHOR_CHOICES,
    MONITOR_CHOICES,
    AppConfig,
    default_config_path,
    load_config,
    save_config,
    user_data_dir,
)
from hand_mouse.engine import TrackingEngine
from hand_mouse.macros import (
    NullKeyboardBackend,
    add_macro,
    create_keyboard_backend,
    execute_macro,
    remove_macro,
)
from hand_mouse.hotkeys import HotkeyListener
from hand_mouse.landmarks import ANCHOR_INDEX, ANCHOR_PALM
from hand_mouse.menu_layout import (
    CAMERA_MINI_H,
    CAMERA_MINI_W,
    MENU_H,
    MENU_W,
    OVERLAY_ALPHA,
    PANEL_W,
    RAIL_GAP,
    RAIL_W,
    TRANSPARENT_COLOR,
    geometry_string,
    initial_menu_state,
    monitor_for_point,
    os_cursor_pos,
    place_camera_mini,
    place_menu,
    placement_desktop,
)
from hand_mouse.monitors import MONITOR_LOCK, MONITOR_SPAN
from hand_mouse.mouse_backend import create_mouse_backend
from hand_mouse.sounds import SoundPlayer
from hand_mouse.tray import TrayIcon
from hand_mouse.updater import project_root, run_update


FROST = "#F7F4EE"
PEARL = "#EFEAE1"
SILVER = "#D8D2C6"
LINE = "#E4DDD0"
INK = "#2C2924"
MUTED = "#7A746A"
GOLD = "#C4A046"
GOLD_DEEP = "#9A7A2C"
AMBER = "#D9A441"
WHITE = "#FFFCF7"
ROW = "#F3EEE4"
ROW_ACTIVE = "#F6E7C2"
DANGER = "#B85C4A"
FAMILY = "DejaVu Sans"

RAIL_ITEMS = (
    ("apps", "Apps"),
    ("control", "Link"),
    ("displays", "Screens"),
    ("actions", "Macros"),
    ("camera", "Cam"),
    ("calibration", "Tune"),
    ("close", "Hide"),
)

WALLPAPER_CANDIDATES = (
    Path("/usr/share/backgrounds/macos-wallpaper.png"),
    Path("/usr/share/backgrounds/desktop-background-1.png"),
)


class HandMouseApp(tk.Tk):
    def __init__(
        self,
        *,
        demo: bool = False,
        config_path: Path | None = None,
        screenshot_path: Path | None = None,
        screenshot_delay: float = 2.8,
    ) -> None:
        super().__init__()
        self.demo = demo
        self.config_path = Path(config_path) if config_path is not None else default_config_path()
        self.screenshot_path = Path(screenshot_path) if screenshot_path else None
        self.screenshot_delay = screenshot_delay
        self.config_data = load_config(self.config_path)
        self._save_job: str | None = None
        self._closing = False
        self._camera_photo = None
        self._wallpaper_photo = None
        self._hits: list[tuple[float, float, float, float, str, object]] = []
        self._ripples: list[tuple[float, float, float]] = []
        self._drag_slider: str | None = None
        self._hover_key: tuple | None = None
        self._menu_origin = (0, 0)
        self.menu = initial_menu_state(
            demo=demo,
            screenshot=screenshot_path is not None,
            show_camera_on_start=self.config_data.show_camera_on_start,
        )
        self._camera_user_moved = False
        self._camera_drag: tuple[int, int] | None = None
        self.keyboard = NullKeyboardBackend() if demo or sys.platform != "win32" else create_keyboard_backend()
        self.app_log = AppActionLog()
        self._macros_scroll = 0
        self._target_hwnd: int | None = None
        self._open_windows = []
        self._windows_at = 0.0
        self._apps_scroll = 0
        self._toast = ""
        self._toast_until = 0.0
        self._cameras: list[int] = [0]
        self._last_click_events: tuple[str, ...] = ()
        self._update_status = "Check for updates"
        self._update_busy = False
        # Linux / demo cannot punch a real transparent hole, so they composite
        # the floating menu over a borderless wallpaper instead.
        self.demo_backdrop = bool(demo or screenshot_path or sys.platform != "win32")

        self.title("AirMenu")
        self.withdraw()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda _e: self._collapse_menu())
        self.bind("<F7>", lambda _e: self._toggle_menu())
        self.bind("<F8>", lambda _e: self._toggle_pause())
        self.bind("<F9>", lambda _e: self._cycle_monitor())
        self.bind("<Control-Shift-Q>", lambda _e: self._on_close())
        self.bind("<Control-Shift-q>", lambda _e: self._on_close())

        self.mouse = create_mouse_backend(demo=demo)
        self.engine = TrackingEngine(self.config_data, demo=demo, mouse=self.mouse)
        self.engine.set_paused(True)
        if demo and len(self.engine.desktop.monitors) >= 2:
            primary = self.engine.desktop.primary_monitor()
            self.engine.set_monitor(primary.index, warp=False)
            self.config_data.locked_monitor = primary.index

        self.sounds = SoundPlayer(
            enabled=self.config_data.sound_enabled,
            directory=user_data_dir() / "sounds",
        )
        self._build()
        self.engine.start()
        self.hotkeys = HotkeyListener(
            self._hotkey_toggle,
            self._hotkey_cycle_monitor,
            self._hotkey_summon,
            self._hotkey_quit,
        )
        self.hotkeys.start()
        self.tray = TrayIcon(on_show=self._tray_show, on_quit=self._hotkey_quit)
        self.tray.start()
        if self.menu.open:
            self._show_menu(play_sound=False)
        if self.menu.camera_visible:
            self._show_camera()
        self.after(30, self._tick)
        if self.screenshot_path is not None:
            self.after(int(self.screenshot_delay * 1000), self._capture_screenshot)

    def _build(self) -> None:
        self.backdrop = None
        self.overlay = None
        if self.demo_backdrop:
            self.backdrop = tk.Toplevel(self)
            self.backdrop.overrideredirect(True)
            self.backdrop.attributes("-topmost", True)
            self.backdrop.configure(bg="#1B2430")
            sw = max(self.winfo_screenwidth(), 1280)
            sh = max(self.winfo_screenheight(), 720)
            self.backdrop.geometry(geometry_string(sw, sh, 0, 0))
            self.canvas = tk.Canvas(self.backdrop, bg="#1B2430", highlightthickness=0, bd=0)
            self.canvas.pack(fill="both", expand=True)
            self._bind_canvas(self.canvas)
            self.backdrop.bind("<F7>", lambda _e: self._toggle_menu())
            self.backdrop.bind("<Escape>", lambda _e: self._collapse_menu())
            self.backdrop.bind("<Control-Shift-Q>", lambda _e: self._on_close())
            if not self.menu.open:
                self.backdrop.withdraw()
        else:
            self.overlay = tk.Toplevel(self)
            self.overlay.overrideredirect(True)
            self.overlay.attributes("-topmost", True)
            try:
                self.overlay.attributes("-alpha", OVERLAY_ALPHA)
            except tk.TclError:
                pass
            try:
                self.overlay.configure(bg=TRANSPARENT_COLOR)
                self.overlay.attributes("-transparentcolor", TRANSPARENT_COLOR)
            except tk.TclError:
                self.overlay.configure(bg=FROST)
            self.canvas = tk.Canvas(
                self.overlay,
                width=MENU_W,
                height=MENU_H,
                bg=TRANSPARENT_COLOR,
                highlightthickness=0,
                bd=0,
            )
            self.canvas.pack(fill="both", expand=True)
            self._bind_canvas(self.canvas)
            self.overlay.bind("<F7>", lambda _e: self._toggle_menu())
            self.overlay.bind("<Escape>", lambda _e: self._collapse_menu())
            self.overlay.withdraw()
            self._apply_noactivate(self.overlay)

        self._build_camera_mini()

    def _bind_canvas(self, canvas: tk.Canvas) -> None:
        canvas.bind("<Button-1>", self._on_down)
        canvas.bind("<B1-Motion>", self._on_drag)
        canvas.bind("<ButtonRelease-1>", self._on_up)
        canvas.bind("<Motion>", self._on_motion)
        canvas.bind("<MouseWheel>", self._on_wheel)
        canvas.bind("<Button-4>", lambda e: self._scroll_apps(-1))
        canvas.bind("<Button-5>", lambda e: self._scroll_apps(1))

    def _build_camera_mini(self) -> None:
        self.camera_win = tk.Toplevel(self)
        self.camera_win.title("AirMenu Camera")
        self.camera_win.configure(bg=FROST, highlightbackground=GOLD, highlightthickness=1)
        self.camera_win.attributes("-topmost", True)
        self.camera_win.overrideredirect(True)
        self.camera_win.protocol("WM_DELETE_WINDOW", self._hide_camera)
        self.camera_win.bind("<F7>", lambda _e: self._toggle_menu())
        self.camera_win.bind("<F8>", lambda _e: self._toggle_pause())
        self.camera_win.bind("<Escape>", lambda _e: self._hide_camera())

        top = tk.Frame(self.camera_win, bg=PEARL, height=28)
        top.pack(fill="x")
        top.pack_propagate(False)
        self.camera_lock = tk.Label(
            top, text="NO HAND", bg=PEARL, fg=INK, font=(FAMILY, 8, "bold"), anchor="w"
        )
        self.camera_lock.pack(side="left", padx=8)
        hide = tk.Label(top, text="×", bg=PEARL, fg=DANGER, font=(FAMILY, 12, "bold"), cursor="hand2")
        hide.pack(side="right", padx=8)
        hide.bind("<Button-1>", lambda _e: self._hide_camera())
        for widget in (top, self.camera_lock):
            widget.bind("<ButtonPress-1>", self._camera_drag_start)
            widget.bind("<B1-Motion>", self._camera_drag_move)
            widget.bind("<ButtonRelease-1>", self._camera_drag_end)

        self.camera_canvas = tk.Canvas(
            self.camera_win,
            width=CAMERA_MINI_W,
            height=118,
            bg="#2A2723",
            highlightthickness=0,
            bd=0,
        )
        self.camera_canvas.pack(fill="both", expand=True)

        bottom = tk.Frame(self.camera_win, bg=FROST, height=64)
        bottom.pack(fill="x")
        bottom.pack_propagate(False)
        self.camera_gesture = tk.Label(
            bottom, text="Show your hand", bg=FROST, fg=GOLD_DEEP, font=(FAMILY, 8, "bold"), anchor="w"
        )
        self.camera_gesture.pack(fill="x", padx=8, pady=(4, 2))
        buttons = tk.Frame(bottom, bg=FROST)
        buttons.pack(fill="x", padx=6, pady=(0, 6))
        self.camera_mouse_btn = tk.Button(
            buttons,
            text="OS Mouse: PAUSED (F8)",
            command=self._toggle_pause,
            bg=GOLD,
            fg=WHITE,
            activebackground=GOLD_DEEP,
            activeforeground=WHITE,
            relief="flat",
            bd=0,
            font=(FAMILY, 8, "bold"),
            cursor="hand2",
        )
        self.camera_mouse_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.camera_menu_btn = tk.Button(
            buttons,
            text="Menu (F7)",
            command=self._toggle_menu,
            bg=WHITE,
            fg=INK,
            activebackground=ROW_ACTIVE,
            relief="flat",
            bd=0,
            font=(FAMILY, 8, "bold"),
            cursor="hand2",
        )
        self.camera_menu_btn.pack(side="left", fill="x", expand=True)
        self.camera_win.geometry(geometry_string(CAMERA_MINI_W, CAMERA_MINI_H, 40, 40))
        self.camera_win.withdraw()
        self._apply_noactivate(self.camera_win)

    def _camera_drag_start(self, event) -> None:
        self._camera_drag = (event.x_root - self.camera_win.winfo_x(), event.y_root - self.camera_win.winfo_y())

    def _camera_drag_move(self, event) -> None:
        if self._camera_drag is None:
            return
        x = event.x_root - self._camera_drag[0]
        y = event.y_root - self._camera_drag[1]
        self.camera_win.geometry(geometry_string(CAMERA_MINI_W, CAMERA_MINI_H, x, y))
        self._camera_user_moved = True

    def _camera_drag_end(self, _event) -> None:
        self._camera_drag = None

    def _persist_camera_visibility(self) -> None:
        self.config_data.show_camera_on_start = bool(self.menu.camera_visible)
        self._queue_save()

    def _show_camera(self) -> None:
        self.menu.camera_visible = True
        if not self._camera_user_moved:
            self._place_camera_window()
        self.camera_win.deiconify()
        self.camera_win.lift()
        self.camera_win.attributes("-topmost", True)

    def _hide_camera(self) -> None:
        self.menu.camera_visible = False
        self.camera_win.withdraw()
        self._persist_camera_visibility()

    def _toggle_camera(self) -> None:
        if self.menu.camera_visible:
            self._hide_camera()
        else:
            self._show_camera()
            self._persist_camera_visibility()

    def _place_camera_window(self) -> None:
        preview = self.engine.snapshot()
        screen_w = max(self.winfo_screenwidth(), 800)
        screen_h = max(self.winfo_screenheight(), 600)
        desktop = placement_desktop(
            preview.desktop or self.engine.desktop,
            demo=self.demo_backdrop,
            screen_w=screen_w,
            screen_h=screen_h,
        )
        monitor = desktop.primary_monitor()
        x, y = place_camera_mini(monitor)
        self.camera_win.geometry(geometry_string(CAMERA_MINI_W, CAMERA_MINI_H, x, y))

    def _hotkey_toggle(self) -> None:
        self.after(0, self._toggle_pause)

    def _hotkey_cycle_monitor(self) -> None:
        self.after(0, self._cycle_monitor)

    def _hotkey_summon(self) -> None:
        self.after(0, self._toggle_menu)

    def _hotkey_quit(self) -> None:
        self.after(0, self._on_close)

    def _tray_show(self) -> None:
        self.after(0, self._summon_menu)

    def _toggle_pause(self) -> None:
        self.engine.toggle_paused()
        self.sounds.play("select")

    def _cycle_monitor(self) -> None:
        index = self.engine.cycle_monitor()
        self.config_data.locked_monitor = index
        self._queue_save()
        self.sounds.play("select")
        self._toast_msg(f"Display {index}")

    def _toggle_menu(self) -> None:
        if self.menu.open:
            self._collapse_menu()
        else:
            self._summon_menu()
        self._sync_overlay_guard()

    def _summon_menu(self) -> None:
        self.menu.summon()
        self._refresh_windows(force=True)
        self._show_menu(play_sound=True)

    def _collapse_menu(self) -> None:
        was_open = self.menu.open
        self.menu.collapse()
        if self.overlay is not None:
            self.overlay.withdraw()
        if self.backdrop is not None:
            self.backdrop.withdraw()
        if was_open:
            self.sounds.play("dismiss")
        self._sync_overlay_guard()

    def _show_menu(self, *, play_sound: bool) -> None:
        self._place_menu_window()
        if self.backdrop is not None:
            self.backdrop.deiconify()
            self.backdrop.lift()
        if self.overlay is not None:
            self.overlay.deiconify()
            self.overlay.lift()
        if play_sound:
            self.sounds.play("summon")
        self._sync_overlay_guard()

    def _active_cursor(self, preview=None) -> tuple[int, int] | None:
        point = os_cursor_pos()
        if point is not None:
            return point
        if preview is not None and preview.cursor is not None and not self.demo_backdrop:
            return preview.cursor
        return None

    def _place_menu_window(self) -> None:
        preview = self.engine.snapshot()
        screen_w = max(self.winfo_screenwidth(), 800)
        screen_h = max(self.winfo_screenheight(), 600)
        desktop = placement_desktop(
            preview.desktop or self.engine.desktop,
            demo=self.demo_backdrop,
            screen_w=screen_w,
            screen_h=screen_h,
        )
        cursor = self._active_cursor(preview)
        monitor = monitor_for_point(desktop, cursor)
        x, y = place_menu(monitor, cursor=cursor)
        self._menu_origin = (x, y)
        if self.overlay is not None:
            self.overlay.geometry(geometry_string(MENU_W, MENU_H, x, y))

    def _overlay_screen_rect(self) -> tuple[int, int, int, int] | None:
        if not self.menu.open:
            return None
        x, y = self._menu_origin
        return int(x), int(y), MENU_W, MENU_H

    def _sync_overlay_guard(self) -> None:
        self.engine.set_overlay_guard(self._overlay_screen_rect())

    def _screen_to_canvas(self, x: int, y: int) -> tuple[float, float]:
        if self.overlay is not None:
            origin_x, origin_y = self._menu_origin
            return float(x - origin_x), float(y - origin_y)
        return float(x), float(y)

    def _route_menu_gestures(self, preview) -> None:
        """Keep hand pinches on the overlay from clicking the desktop through it."""
        if preview.os_paused or not self.menu.open or preview.cursor is None:
            return
        rect = self._overlay_screen_rect()
        if rect is None:
            return
        left, top, width, height = rect
        cursor_x, cursor_y = preview.cursor
        if not (left <= cursor_x < left + width and top <= cursor_y < top + height):
            return
        events = tuple(preview.events)
        if not events:
            return
        canvas_x, canvas_y = self._screen_to_canvas(cursor_x, cursor_y)
        event = type("HandMenuEvent", (), {"x": canvas_x, "y": canvas_y})()
        names = set(events)
        if names & {"left_down", "LEFT_DOWN"}:
            self._on_down(event)
        if names & {"left_click", "LEFT_CLICK"}:
            self._on_down(event)
            self._on_up(event)
        elif names & {"left_up", "LEFT_UP"}:
            self._on_up(event)

    def _toast_msg(self, text: str, seconds: float = 1.6) -> None:
        self._toast = text
        self._toast_until = time.perf_counter() + seconds

    def _queue_save(self) -> None:
        if self._save_job is not None:
            self.after_cancel(self._save_job)
        self._save_job = self.after(400, self._save_now)

    def _save_now(self) -> None:
        self._save_job = None
        save_config(self.config_data, self.config_path)
        self.engine.update_config(self.config_data)
        self.sounds.set_enabled(self.config_data.sound_enabled)

    def _refresh_windows(self, *, force: bool = False) -> None:
        now = time.perf_counter()
        if not force and now - self._windows_at < 1.0:
            return
        own = []
        try:
            own.append(int(self.winfo_id()))
            own.append(int(self.camera_win.winfo_id()))
            if self.overlay is not None:
                own.append(int(self.overlay.winfo_id()))
            if self.backdrop is not None:
                own.append(int(self.backdrop.winfo_id()))
        except Exception:
            pass
        self._open_windows = list_open_windows(demo=self.demo or sys.platform != "win32", own_hwnds=own)
        self._windows_at = now

    def _tick(self) -> None:
        if self._closing:
            return
        preview = self.engine.snapshot()
        self._remember_target_window()
        if preview.swipe_summon and not self.menu.open:
            self._summon_menu()
        elif preview.swipe_dismiss and self.menu.open:
            self._collapse_menu()
        self._sync_overlay_guard()
        if preview.monitor_index:
            self.config_data.locked_monitor = preview.monitor_index
        events = tuple(preview.events)
        if (
            not preview.os_paused
            and events != self._last_click_events
            and any(name in events for name in ("left_click", "right_click", "LEFT_CLICK", "RIGHT_CLICK"))
        ):
            self.sounds.play("click")
        self._last_click_events = events
        self._route_menu_gestures(preview)
        if self.menu.open and self.menu.panel == "apps":
            self._refresh_windows()
        if self.menu.open:
            self._draw(preview)
        self._draw_camera(preview)
        self.after(33, self._tick)

    def _draw(self, preview) -> None:
        self.canvas.delete("all")
        self._hits.clear()
        width = max(self.canvas.winfo_width(), 1)
        height = max(self.canvas.winfo_height(), 1)
        if self.demo_backdrop:
            self._draw_wallpaper(width, height)
            self._place_menu_window()
            menu_x, menu_y = self._menu_origin
        else:
            menu_x, menu_y = 0, 0
        self._draw_menu(preview, menu_x, menu_y)
        self._draw_ripples()
        if self._toast and time.perf_counter() < self._toast_until:
            self._draw_toast(width, height)

    def _draw_wallpaper(self, width: int, height: int) -> None:
        if self._wallpaper_photo is None or getattr(self, "_wallpaper_size", None) != (width, height):
            image = self._load_wallpaper(width, height)
            self._wallpaper_photo = ImageTk.PhotoImage(image)
            self._wallpaper_size = (width, height)
        self.canvas.create_image(0, 0, image=self._wallpaper_photo, anchor="nw")

    def _load_wallpaper(self, width: int, height: int) -> Image.Image:
        for candidate in WALLPAPER_CANDIDATES:
            if candidate.is_file():
                image = Image.open(candidate).convert("RGB")
                return image.resize((width, height), Image.Resampling.LANCZOS)
        image = Image.new("RGB", (width, height), "#6E8CA8")
        return image

    def _draw_menu(self, preview, x: float, y: float) -> None:
        # Floating circles, with the desktop showing through the gap beside the panel.
        for index, (panel, label) in enumerate(RAIL_ITEMS):
            cy = y + 46 + index * 82
            cx = x + RAIL_W / 2
            active = self.menu.panel == panel or (panel == "camera" and self.menu.camera_visible)
            fill = GOLD if active else WHITE
            outline = GOLD_DEEP if active else SILVER
            text = WHITE if active else INK
            self.canvas.create_oval(cx - 26, cy - 26, cx + 26, cy + 26, fill=fill, outline=outline, width=2)
            self._draw_rail_icon(panel, cx, cy - 1, text)
            self.canvas.create_rectangle(cx - 28, cy + 30, cx + 28, cy + 46, fill=FROST, outline="")
            self.canvas.create_text(cx, cy + 38, text=label, fill=GOLD_DEEP if active else MUTED, font=(FAMILY, 8))
            self._hit(cx - 30, cy - 30, cx + 30, cy + 48, "rail", panel)

        px = x + RAIL_W + RAIL_GAP
        self.canvas.create_rectangle(px + 5, y + 8, px + PANEL_W + 5, y + MENU_H - 4, fill="#C8C0B2", outline="")
        self.canvas.create_rectangle(px, y, px + PANEL_W, y + MENU_H - 12, fill=FROST, outline=SILVER, width=1)
        self._draw_panel(preview, px, y, PANEL_W, MENU_H - 12)

    def _draw_rail_icon(self, panel: str, cx: float, cy: float, color: str) -> None:
        if panel == "apps":
            for dx, dy in ((-8, -8), (2, -8), (-8, 2), (2, 2)):
                self.canvas.create_rectangle(cx + dx, cy + dy, cx + dx + 6, cy + dy + 6, fill=color, outline="")
        elif panel == "control":
            self.canvas.create_oval(cx - 7, cy - 7, cx + 7, cy + 7, outline=color, width=2)
            self.canvas.create_line(cx - 3, cy - 4, cx - 3, cy + 4, fill=color, width=2)
            self.canvas.create_line(cx + 3, cy - 4, cx + 3, cy + 4, fill=color, width=2)
        elif panel == "displays":
            self.canvas.create_rectangle(cx - 11, cy - 7, cx + 1, cy + 5, outline=color, width=2)
            self.canvas.create_rectangle(cx - 1, cy - 3, cx + 11, cy + 8, outline=color, width=2)
        elif panel == "actions":
            self.canvas.create_polygon(
                cx, cy - 9, cx + 7, cy + 1, cx + 2, cy + 1, cx + 4, cy + 9, cx - 6, cy - 1, cx - 1, cy - 1,
                fill=color, outline="",
            )
        elif panel == "camera":
            self.canvas.create_rectangle(cx - 9, cy - 5, cx + 9, cy + 6, outline=color, width=2)
            self.canvas.create_oval(cx - 3, cy - 3, cx + 3, cy + 3, outline=color, width=2)
            self.canvas.create_rectangle(cx - 4, cy - 8, cx + 2, cy - 5, fill=color, outline="")
        elif panel == "calibration":
            self.canvas.create_line(cx - 9, cy - 5, cx + 9, cy - 5, fill=color, width=2)
            self.canvas.create_line(cx - 9, cy + 5, cx + 9, cy + 5, fill=color, width=2)
            self.canvas.create_oval(cx + 1, cy - 8, cx + 7, cy - 2, fill=color, outline="")
            self.canvas.create_oval(cx - 7, cy + 2, cx - 1, cy + 8, fill=color, outline="")
        else:
            self.canvas.create_line(cx - 6, cy - 6, cx + 6, cy + 6, fill=color, width=2)
            self.canvas.create_line(cx + 6, cy - 6, cx - 6, cy + 6, fill=color, width=2)

    def _draw_panel(self, preview, x: float, y: float, w: float, h: float) -> None:
        panel = self.menu.panel
        titles = {
            "apps": "Apps",
            "control": "Control",
            "displays": "Displays",
            "actions": "Macros",
            "camera": "Camera",
            "calibration": "Calibration",
        }
        self.canvas.create_text(
            x + 18, y + 28, text=titles.get(panel, "AirMenu"), fill=INK, anchor="w", font=(FAMILY, 16, "bold")
        )
        self.canvas.create_line(x + 18, y + 48, x + w - 18, y + 48, fill=LINE)
        if panel == "apps":
            self._draw_apps_panel(x, y, w, h)
        elif panel == "control":
            self._draw_control_panel(preview, x, y, w)
        elif panel == "displays":
            self._draw_displays_panel(preview, x, y, w)
        elif panel == "actions":
            self._draw_actions_panel(x, y, w)
        elif panel == "camera":
            self._draw_camera_panel(preview, x, y, w)
        else:
            self._draw_calibration_panel(x, y, w)
        footer = "Swipe up  ·  F7 hide  ·  F8 pause"
        self.canvas.create_text(x + w / 2, y + h - 18, text=footer, fill=MUTED, font=(FAMILY, 8))

    def _draw_apps_panel(self, x: float, y: float, w: float, h: float) -> None:
        self.canvas.create_text(
            x + 18, y + 66, text="OPEN WINDOWS", fill=GOLD_DEEP, anchor="w", font=(FAMILY, 9, "bold")
        )
        windows = self._open_windows
        row_h = 34
        visible_windows = 5
        start = min(self._apps_scroll, max(len(windows) - visible_windows, 0))
        shown = windows[start : start + visible_windows]
        top = y + 80
        if not shown:
            self.canvas.create_text(x + 18, top + 12, text="No open windows", fill=MUTED, anchor="w", font=(FAMILY, 11))
        for i, window in enumerate(shown):
            ry = top + i * row_h
            self.canvas.create_rectangle(x + 14, ry, x + w - 14, ry + 30, fill=ROW, outline="")
            title = window.title if len(window.title) <= 28 else window.title[:27] + "…"
            self.canvas.create_text(x + 24, ry + 15, text=title, fill=INK, anchor="w", font=(FAMILY, 10))
            self._hit(x + 14, ry, x + w - 14, ry + 30, "focus", window.hwnd)

        pin_top = top + visible_windows * row_h + 16
        self.canvas.create_text(
            x + 18, pin_top, text="PINNED", fill=GOLD_DEEP, anchor="w", font=(FAMILY, 9, "bold")
        )
        pinned = list(self.config_data.pinned_apps)
        pin_row = pin_top + 14
        max_pins = 5
        for i, item in enumerate(pinned[:max_pins]):
            ry = pin_row + i * row_h
            self.canvas.create_rectangle(x + 14, ry, x + w - 14, ry + 30, fill=WHITE, outline=LINE)
            self.canvas.create_text(x + 24, ry + 15, text=item["name"], fill=INK, anchor="w", font=(FAMILY, 10))
            self.canvas.create_text(x + w - 28, ry + 15, text="×", fill=DANGER, font=(FAMILY, 12, "bold"))
            self._hit(x + 14, ry, x + w - 46, ry + 30, "launch", item["path"])
            self._hit(x + w - 44, ry, x + w - 14, ry + 30, "unpin", item["path"])

        add_y = pin_row + min(len(pinned), max_pins) * row_h + 8
        if add_y + 34 < y + h - 36:
            self.canvas.create_rectangle(x + 14, add_y, x + w - 14, add_y + 32, fill=ROW_ACTIVE, outline=GOLD)
            self.canvas.create_text(
                x + w / 2, add_y + 16, text="+  Add App", fill=GOLD_DEEP, font=(FAMILY, 11, "bold")
            )
            self._hit(x + 14, add_y, x + w - 14, add_y + 32, "add_app", None)

    def _draw_control_panel(self, preview, x: float, y: float, w: float) -> None:
        paused = preview.os_paused
        label = "Engage OS mouse" if paused else "Pause OS mouse"
        fill = GOLD if paused else WHITE
        text = WHITE if paused else INK
        self.canvas.create_rectangle(x + 18, y + 70, x + w - 18, y + 112, fill=fill, outline=GOLD)
        self.canvas.create_text(x + w / 2, y + 91, text=label, fill=text, font=(FAMILY, 12, "bold"))
        self._hit(x + 18, y + 70, x + w - 18, y + 112, "pause", None)
        lines = [
            f"Status   {preview.status}",
            f"Hand     {'yes' if preview.hand_present else 'no'}",
            f"Move     {'Index Up' if preview.pointing or preview.dragging else 'parked'}",
            f"Pinch    {preview.pinch_percent * 100:4.0f}%",
            f"Lock     {'yes' if preview.cursor_locked else 'no'}",
            "Move: Index Up",
            "Click: Thumb+Index",
            "Drag: Thumb+Middle",
        ]
        for i, line in enumerate(lines):
            self.canvas.create_text(x + 22, y + 132 + i * 22, text=line, fill=INK, anchor="w", font=(FAMILY, 11))
        self._toggle_row(x, y + 340, w, "Touch mode", self.config_data.touch_mode, "touch")
        self._toggle_row(x, y + 382, w, "Two-finger scroll", self.config_data.scroll_enabled, "scroll")
        self._toggle_row(x, y + 424, w, "Sound Effects", self.config_data.sound_enabled, "sound")

    def _draw_displays_panel(self, preview, x: float, y: float, w: float) -> None:
        desktop = preview.desktop or self.engine.desktop
        for i, (mode, label) in enumerate(MONITOR_CHOICES):
            ry = y + 68 + i * 40
            active = self.config_data.monitor_mode == mode
            self.canvas.create_rectangle(
                x + 18, ry, x + w - 18, ry + 34, fill=ROW_ACTIVE if active else ROW, outline=GOLD if active else LINE
            )
            self.canvas.create_text(x + 30, ry + 17, text=label, fill=INK, anchor="w", font=(FAMILY, 11))
            self._hit(x + 18, ry, x + w - 18, ry + 34, "monitor_mode", mode)
        top = y + 200
        self.canvas.create_text(x + 18, top, text="DISPLAYS", fill=GOLD_DEEP, anchor="w", font=(FAMILY, 9, "bold"))
        for i, monitor in enumerate(desktop.monitors):
            ry = top + 16 + i * 52
            active = monitor.index == preview.monitor_index
            self.canvas.create_rectangle(
                x + 18, ry, x + w - 18, ry + 46, fill=WHITE, outline=GOLD if active else SILVER, width=2
            )
            self.canvas.create_text(
                x + 30, ry + 16, text=monitor.label, fill=INK, anchor="w", font=(FAMILY, 11, "bold")
            )
            self.canvas.create_text(
                x + 30,
                ry + 34,
                text=f"{monitor.width}×{monitor.height}  ({monitor.x}, {monitor.y})",
                fill=MUTED,
                anchor="w",
                font=(FAMILY, 9),
            )
            self._hit(x + 18, ry, x + w - 18, ry + 46, "monitor", monitor.index)

    def _draw_actions_panel(self, x: float, y: float, w: float) -> None:
        macros = list(self.config_data.macros)
        row_h = 34
        visible = 11
        start = min(self._macros_scroll, max(len(macros) - visible, 0))
        shown = macros[start : start + visible]
        for i, macro in enumerate(shown):
            ry = y + 58 + i * row_h
            self.canvas.create_rectangle(x + 18, ry, x + w - 18, ry + 30, fill=ROW, outline=LINE)
            label = f"{macro.get('name', 'Macro')}   {macro.get('combo', '')}"
            self.canvas.create_text(x + 28, ry + 15, text=label, fill=INK, anchor="w", font=(FAMILY, 10))
            self.canvas.create_text(x + w - 30, ry + 15, text="×", fill="#B85C4A", font=(FAMILY, 12, "bold"))
            self._hit(x + 18, ry, x + w - 48, ry + 30, "macro", start + i)
            self._hit(x + w - 46, ry, x + w - 18, ry + 30, "delete_macro", start + i)
        add_y = y + 58 + min(len(shown), visible) * row_h + 6
        self.canvas.create_rectangle(x + 18, add_y, x + w - 18, add_y + 32, fill=ROW_ACTIVE, outline=GOLD)
        self.canvas.create_text(x + w / 2, add_y + 16, text="+ Add Macro", fill=GOLD_DEEP, font=(FAMILY, 11, "bold"))
        self._hit(x + 18, add_y, x + w - 18, add_y + 32, "add_macro", None)

    def _draw_camera_panel(self, preview, x: float, y: float, w: float) -> None:
        state = "visible" if self.menu.camera_visible else "hidden"
        self.canvas.create_text(
            x + 18, y + 72, text=f"Mini window is {state}.", fill=INK, anchor="w", font=(FAMILY, 11)
        )
        self.canvas.create_rectangle(x + 18, y + 100, x + w - 18, y + 140, fill=ROW, outline=LINE)
        self.canvas.create_text(x + w / 2, y + 120, text="Toggle camera window", fill=INK, font=(FAMILY, 11))
        self._hit(x + 18, y + 100, x + w - 18, y + 140, "toggle_camera", None)
        self._toggle_row(x, y + 160, w, "Mirror camera", self.config_data.mirror, "mirror")
        cam_label = f"Camera {self.config_data.camera_index}"
        self.canvas.create_rectangle(x + 18, y + 214, x + w - 18, y + 254, fill=ROW, outline=LINE)
        self.canvas.create_text(x + w / 2, y + 234, text=f"Next camera  ·  {cam_label}", fill=INK, font=(FAMILY, 11))
        self._hit(x + 18, y + 214, x + w - 18, y + 254, "next_camera", None)
        self.canvas.create_text(
            x + 18, y + 280, text=preview.model_status, fill=MUTED, anchor="w", font=(FAMILY, 10)
        )

    def _draw_calibration_panel(self, x: float, y: float, w: float) -> None:
        sliders = (
            ("margin", "Active zone", self.config_data.active_zone_margin, 0.02, 0.35),
            ("smooth", "Smoothing", self.config_data.smoothing, 0.0, 1.0),
            ("dead", "Dead zone", self.config_data.dead_zone, 0.0, 1.0),
            ("pinch", "Pinch sensitivity", self.config_data.pinch_sensitivity, 0.0, 1.0),
        )
        for i, (key, label, value, lo, hi) in enumerate(sliders):
            top = y + 64 + i * 56
            self.canvas.create_text(x + 18, top, text=f"{label}  {value:.2f}", fill=INK, anchor="w", font=(FAMILY, 10))
            track_y = top + 22
            self.canvas.create_rectangle(x + 18, track_y, x + w - 18, track_y + 8, fill=SILVER, outline="")
            frac = 0.0 if hi <= lo else (value - lo) / (hi - lo)
            knob_x = x + 18 + frac * (w - 36)
            self.canvas.create_oval(knob_x - 8, track_y - 6, knob_x + 8, track_y + 14, fill=GOLD, outline=GOLD_DEEP)
            self._hit(x + 18, track_y - 10, x + w - 18, track_y + 18, "slider", key)
        self._toggle_row(x, y + 300, w, "Pre-pinch lock", self.config_data.pinch_lock, "pinch_lock")
        self._toggle_row(x, y + 342, w, "Sound Effects", self.config_data.sound_enabled, "sound")
        anchor = "Palm / knuckle" if self.config_data.anchor_mode == ANCHOR_PALM else "Index fingertip"
        self.canvas.create_rectangle(x + 18, y + 384, x + w - 18, y + 422, fill=ROW, outline=LINE)
        self.canvas.create_text(x + 30, y + 403, text=f"Anchor  ·  {anchor}", fill=INK, anchor="w", font=(FAMILY, 11))
        self._hit(x + 18, y + 384, x + w - 18, y + 422, "anchor", None)
        status = self._update_status if len(self._update_status) <= 34 else self._update_status[:33] + "…"
        self.canvas.create_text(x + 18, y + 440, text=status, fill=MUTED, anchor="w", font=(FAMILY, 9))
        self.canvas.create_rectangle(x + 18, y + 454, x + w - 18, y + 488, fill=ROW, outline=LINE)
        self.canvas.create_text(x + w / 2, y + 471, text="Check for Updates", fill=INK, font=(FAMILY, 11))
        self._hit(x + 18, y + 454, x + w - 18, y + 488, "check_update", None)
        self.canvas.create_rectangle(x + 18, y + 496, x + w - 18, y + 530, fill=ROW_ACTIVE, outline=GOLD)
        self.canvas.create_text(x + w / 2, y + 513, text="Update Now", fill=GOLD_DEEP, font=(FAMILY, 11, "bold"))
        self._hit(x + 18, y + 496, x + w - 18, y + 530, "apply_update", None)
        _ = (ANCHOR_CHOICES, ANCHOR_INDEX)

    def _toggle_row(self, x: float, y: float, w: float, label: str, on: bool, action: str) -> None:
        self.canvas.create_rectangle(x + 18, y, x + w - 18, y + 34, fill=ROW, outline=LINE)
        self.canvas.create_text(x + 30, y + 17, text=label, fill=INK, anchor="w", font=(FAMILY, 11))
        pill = GOLD if on else SILVER
        self.canvas.create_oval(x + w - 58, y + 8, x + w - 28, y + 26, fill=pill, outline="")
        self._hit(x + 18, y, x + w - 18, y + 34, action, None)

    def _draw_camera(self, preview) -> None:
        if not self.menu.camera_visible:
            if self.camera_win.state() != "withdrawn":
                self.camera_win.withdraw()
            return
        if self.camera_win.state() == "withdrawn":
            self._show_camera()
        lock = "HAND LOCKED" if preview.hand_present else "NO HAND"
        cam = f"Cam {self.config_data.camera_index}"
        if preview.error:
            lock = "NO HAND"
            cam = preview.error
        elif preview.model_status and preview.model_status not in {"Idle", "Hand tracking model ready", "Demo feed — synthetic hand"}:
            cam = preview.model_status
        self.camera_lock.configure(text=f"{lock}  ·  {cam}")
        self.camera_gesture.configure(text=preview.gesture_label or preview.status)
        if preview.os_paused:
            self.camera_mouse_btn.configure(text="OS Mouse: PAUSED (F8)", bg=GOLD, fg=WHITE)
        else:
            self.camera_mouse_btn.configure(text="OS Mouse: LIVE", bg=WHITE, fg=INK)
        self.camera_canvas.delete("all")
        frame = preview.frame_bgr
        width = max(self.camera_canvas.winfo_width(), CAMERA_MINI_W)
        height = max(self.camera_canvas.winfo_height(), 118)
        if frame is None:
            message = preview.error or "Starting camera…"
            self.camera_canvas.create_text(width / 2, height / 2, text=message, fill=WHITE, font=(FAMILY, 10))
            return
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = Image.fromarray(rgb).resize((width, height))
        self._camera_photo = ImageTk.PhotoImage(image)
        self.camera_canvas.create_image(0, 0, image=self._camera_photo, anchor="nw")

    def _draw_ripples(self) -> None:
        now = time.perf_counter()
        alive = []
        for x, y, started in self._ripples:
            age = now - started
            if age > 0.45:
                continue
            radius = 8 + age * 70
            self.canvas.create_oval(x - radius, y - radius, x + radius, y + radius, outline=GOLD, width=2)
            alive.append((x, y, started))
        self._ripples = alive

    def _draw_toast(self, width: int, height: int) -> None:
        text = self._toast
        tw = 12 * len(text) + 28
        x1 = (width - tw) / 2
        y1 = height - 64
        self.canvas.create_rectangle(x1, y1, x1 + tw, y1 + 32, fill=INK, outline="")
        self.canvas.create_text(width / 2, y1 + 16, text=text, fill=WHITE, font=(FAMILY, 10))

    def _hit(self, x1, y1, x2, y2, action: str, payload: object) -> None:
        self._hits.append((x1, y1, x2, y2, action, payload))

    def _hit_at(self, x: float, y: float):
        for x1, y1, x2, y2, action, payload in reversed(self._hits):
            if x1 <= x <= x2 and y1 <= y <= y2:
                return action, payload
        return None, None

    def _on_down(self, event) -> None:
        self._ripples.append((event.x, event.y, time.perf_counter()))
        action, payload = self._hit_at(event.x, event.y)
        if action == "slider":
            self._drag_slider = str(payload)
            self._apply_slider(str(payload), event.x)
            return
        self._drag_slider = None
        if action:
            self._activate(action, payload)

    def _on_drag(self, event) -> None:
        if self._drag_slider:
            self._apply_slider(self._drag_slider, event.x)

    def _on_up(self, _event) -> None:
        if self._drag_slider:
            self._queue_save()
        self._drag_slider = None

    def _on_motion(self, event) -> None:
        action, payload = self._hit_at(event.x, event.y)
        key = (action, payload)
        if action and key != self._hover_key:
            self.sounds.play_hover()
        self._hover_key = key if action else None

    def _on_wheel(self, event) -> None:
        delta = -1 if event.delta > 0 else 1
        if self.menu.panel == "apps":
            self._scroll_apps(delta)
        elif self.menu.panel == "actions":
            self._macros_scroll = max(0, self._macros_scroll + delta)

    def _scroll_apps(self, delta: int) -> None:
        if self.menu.panel != "apps":
            return
        self._apps_scroll = max(0, self._apps_scroll + int(delta))

    def _apply_slider(self, key: str, canvas_x: float) -> None:
        menu_x, _menu_y = self._menu_origin if self.demo_backdrop else (0, 0)
        left = menu_x + RAIL_W + RAIL_GAP + 18
        right = menu_x + RAIL_W + RAIL_GAP + PANEL_W - 18
        frac = 0.0 if right <= left else (canvas_x - left) / (right - left)
        frac = 0.0 if frac < 0 else 1.0 if frac > 1 else frac
        if key == "margin":
            self.config_data.active_zone_margin = 0.02 + frac * (0.35 - 0.02)
        elif key == "smooth":
            self.config_data.smoothing = frac
        elif key == "dead":
            self.config_data.dead_zone = frac
        elif key == "pinch":
            self.config_data.pinch_sensitivity = frac
        self.config_data.clamp()
        self.engine.update_config(self.config_data)

    def _activate(self, action: str, payload: object) -> None:
        if action == "rail":
            panel = str(payload)
            if panel == "close":
                self._collapse_menu()
                return
            self.sounds.play("select")
            if panel == "camera":
                self._toggle_camera()
                self.menu.panel = "camera"
                self.menu.open = True
            else:
                self.menu.select(panel)
            if panel == "apps":
                self._refresh_windows(force=True)
            return
        if action == "focus":
            self.sounds.play("select")
            focus_window(int(payload), demo=self.demo or sys.platform != "win32", log=self.app_log)
            title = next((item.title for item in self._open_windows if item.hwnd == int(payload)), "Window")
            self._toast_msg(f"Switched to {title}")
            return
        if action == "launch":
            self.sounds.play("select")
            launch_app(str(payload), demo=self.demo or sys.platform != "win32", log=self.app_log)
            self._toast_msg("Launching app")
            return
        if action == "unpin":
            self.sounds.play("select")
            self.config_data.pinned_apps = remove_pinned_app(self.config_data.pinned_apps, str(payload))
            self._queue_save()
            self._toast_msg("Removed pin")
            return
        if action == "add_app":
            self.sounds.play("select")
            self._add_app()
            return
        if action == "pause":
            self._toggle_pause()
            return
        if action == "touch":
            self.config_data.touch_mode = not self.config_data.touch_mode
            self._queue_save()
            return
        if action == "scroll":
            self.config_data.scroll_enabled = not self.config_data.scroll_enabled
            self._queue_save()
            return
        if action == "sound":
            self.config_data.sound_enabled = not self.config_data.sound_enabled
            self.sounds.set_enabled(self.config_data.sound_enabled)
            self._queue_save()
            if self.config_data.sound_enabled:
                self.sounds.play("select")
            return
        if action == "mirror":
            self.config_data.mirror = not self.config_data.mirror
            self._queue_save()
            return
        if action == "pinch_lock":
            self.config_data.pinch_lock = not self.config_data.pinch_lock
            self._queue_save()
            return
        if action == "anchor":
            self.config_data.anchor_mode = (
                ANCHOR_INDEX if self.config_data.anchor_mode == ANCHOR_PALM else ANCHOR_PALM
            )
            self._queue_save()
            return
        if action == "toggle_camera":
            self.sounds.play("select")
            self._toggle_camera()
            return
        if action == "next_camera":
            self._cameras = list_cameras(skip_index=self.config_data.camera_index) or [0]
            try:
                pos = self._cameras.index(self.config_data.camera_index)
            except ValueError:
                pos = -1
            self.config_data.camera_index = self._cameras[(pos + 1) % len(self._cameras)]
            self._queue_save()
            return
        if action == "monitor_mode":
            self.sounds.play("select")
            self.config_data.monitor_mode = str(payload)
            self._queue_save()
            return
        if action == "monitor":
            index = int(payload)
            self.engine.set_monitor(index, warp=True)
            self.config_data.locked_monitor = index
            if self.config_data.monitor_mode == MONITOR_SPAN:
                self.config_data.monitor_mode = MONITOR_LOCK
            self._queue_save()
            self.sounds.play("select")
            self._toast_msg(f"Display {index}")
            return
        if action == "macro":
            self.sounds.play("select")
            self._run_macro(int(payload))
            return
        if action == "delete_macro":
            self.sounds.play("select")
            self.config_data.macros = remove_macro(self.config_data.macros, int(payload))
            self._queue_save()
            self._toast_msg("Removed macro")
            return
        if action == "add_macro":
            self.sounds.play("select")
            self._add_macro()
            return
        if action == "check_update":
            self._start_update(apply=False)
            return
        if action == "apply_update":
            self._start_update(apply=True)
            return

    def _start_update(self, *, apply: bool) -> None:
        if self._update_busy:
            return
        self._update_busy = True
        self._update_status = "Updating…" if apply else "Checking…"
        self.sounds.play("select")
        thread = threading.Thread(
            target=self._update_worker,
            args=(apply,),
            name="airmenu-updater",
            daemon=True,
        )
        thread.start()

    def _update_worker(self, apply: bool) -> None:
        result = run_update(project_root(), check_only=not apply)
        self.after(0, lambda: self._finish_update(result.message, result.status))

    def _finish_update(self, message: str, status: str) -> None:
        self._update_busy = False
        if status == "update_available":
            self._update_status = "Update available"
        elif status == "up_to_date":
            self._update_status = "Up to date"
        elif status == "updated":
            self._update_status = "Updated — restart to apply"
        else:
            self._update_status = message or "Update failed"
        self._toast_msg(self._update_status)

    def _apply_noactivate(self, window) -> None:
        if sys.platform != "win32" or window is None:
            return
        try:
            import ctypes

            from hand_mouse.win32 import configure_win32

            configure_win32()
            window.update_idletasks()
            hwnd = int(window.winfo_id())
            user32 = ctypes.windll.user32
            getter = getattr(user32, "GetWindowLongPtrW", None) or user32.GetWindowLongW
            setter = getattr(user32, "SetWindowLongPtrW", None) or user32.SetWindowLongW
            style = int(getter(hwnd, -20))
            setter(hwnd, -20, style | 0x08000000 | 0x00000080)
        except Exception:
            pass

    def _own_hwnds(self) -> set[int]:
        hwnds: set[int] = set()
        for widget in (self, self.camera_win, self.overlay, self.backdrop):
            if widget is None:
                continue
            try:
                hwnds.add(int(widget.winfo_id()))
            except Exception:
                pass
        return hwnds

    def _remember_target_window(self) -> None:
        if sys.platform != "win32":
            return
        try:
            import ctypes

            from hand_mouse.win32 import configure_win32

            configure_win32()
            hwnd = int(ctypes.windll.user32.GetForegroundWindow() or 0)
        except Exception:
            return
        if hwnd and hwnd not in self._own_hwnds():
            self._target_hwnd = hwnd

    def _run_macro(self, index: int) -> None:
        macros = list(self.config_data.macros)
        if not (0 <= index < len(macros)):
            return
        macro = macros[index]
        try:
            execute_macro(
                str(macro.get("combo") or ""),
                backend=self.keyboard,
                target_hwnd=self._target_hwnd,
            )
            self._toast_msg(str(macro.get("name") or "Macro"))
        except Exception as exc:
            self._toast_msg(str(exc))

    def _add_macro(self) -> None:
        parent = self.overlay or self.backdrop or self
        name = simpledialog.askstring("Add Macro", "Macro name:", parent=parent)
        if not name:
            return
        combo = simpledialog.askstring(
            "Add Macro",
            "Key combo (ctrl+shift+t, win+d, alt+f4, f5):",
            parent=parent,
        )
        if not combo:
            return
        try:
            self.config_data.macros = add_macro(self.config_data.macros, name, combo)
        except Exception as exc:
            self._toast_msg(str(exc))
            return
        self._queue_save()
        self._toast_msg(f"Added {name.strip()}")

    def _add_app(self) -> None:
        parent = self.overlay or self.backdrop or self
        path = filedialog.askopenfilename(
            parent=parent,
            title="Pin an app",
            filetypes=[
                ("Apps", "*.exe *.lnk *.bat *.cmd"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return
        self.config_data.pinned_apps = add_pinned_app(
            self.config_data.pinned_apps, path, app_name_from_path(path)
        )
        self._queue_save()
        self._toast_msg(f"Pinned {app_name_from_path(path)}")

    def _capture_screenshot(self) -> None:
        if self.screenshot_path is None:
            return
        self.menu.summon()
        self.menu.camera_visible = False
        self.camera_win.withdraw()
        self._refresh_windows(force=True)
        self._show_menu(play_sound=False)
        preview = self.engine.snapshot()
        self._draw(preview)
        self.update_idletasks()
        self.update()
        path = self.screenshot_path
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            from PIL import ImageGrab

            ImageGrab.grab().save(path)
        except Exception:
            try:
                import subprocess

                subprocess.check_call(["scrot", "-o", str(path)])
            except Exception:
                preview = self.engine.snapshot()
                if preview.frame_bgr is not None:
                    rgb = cv2.cvtColor(preview.frame_bgr, cv2.COLOR_BGR2RGB)
                    Image.fromarray(rgb).save(path)

    def _on_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        try:
            self._save_now()
        except Exception:
            pass
        try:
            self.hotkeys.stop()
        except Exception:
            pass
        try:
            self.tray.stop()
        except Exception:
            pass
        self.engine.stop()
        try:
            self.camera_win.destroy()
        except Exception:
            pass
        self.destroy()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Control the mouse with webcam hand tracking.")
    parser.add_argument("--demo", action="store_true", help="Use a synthetic hand feed (no webcam).")
    parser.add_argument("--config", type=Path, default=None, help="Optional config JSON path.")
    parser.add_argument("--screenshot", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--screenshot-delay", type=float, default=2.8, help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    app = HandMouseApp(
        demo=args.demo,
        config_path=args.config,
        screenshot_path=args.screenshot,
        screenshot_delay=args.screenshot_delay,
    )
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
