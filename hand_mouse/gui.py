"""AirMenu — a frosted floating overlay for hand-tracked desktop control."""

from __future__ import annotations

import argparse
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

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
)
from hand_mouse.desktop_actions import ActionLog
from hand_mouse.engine import TrackingEngine
from hand_mouse.hotkeys import HotkeyListener
from hand_mouse.landmarks import ANCHOR_INDEX, ANCHOR_PALM
from hand_mouse.monitors import MONITOR_LOCK, MONITOR_SPAN
from hand_mouse.mouse_backend import create_mouse_backend
from hand_mouse.touch import MenuState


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
OK = "#5F7F58"
DESK = "#C9C2B4"
DESK_DARK = "#B7B0A2"
FAMILY = "DejaVu Sans"

RAIL_W = 78
PANEL_W = 300
MENU_H = 640
MENU_W = RAIL_W + PANEL_W
ORB = 68

RAIL_ITEMS = (
    ("apps", "Apps"),
    ("control", "Link"),
    ("displays", "Screens"),
    ("actions", "Quick"),
    ("camera", "Cam"),
    ("calibration", "Tune"),
    ("close", "Hide"),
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
        self._preview_photo = None
        self._camera_photo = None
        self._tick_angle = 0.0
        self._hits: list[tuple[float, float, float, float, str, object]] = []
        self._ripples: list[tuple[float, float, float]] = []
        self._drag_slider: str | None = None
        self.menu = MenuState()
        self.actions = ActionLog()
        self.app_log = AppActionLog()
        self._open_windows = []
        self._windows_at = 0.0
        self._apps_scroll = 0
        self._toast = ""
        self._toast_until = 0.0
        self._cameras: list[int] = [0]
        self.stage = bool(demo or screenshot_path)

        self.title("AirMenu")
        self.configure(bg=DESK if self.stage else FROST)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda _e: self._collapse_menu())
        self.bind("<F7>", lambda _e: self._toggle_menu())
        self.bind("<F8>", lambda _e: self._toggle_pause())
        self.bind("<F9>", lambda _e: self._cycle_monitor())

        self.mouse = create_mouse_backend(demo=demo)
        self.engine = TrackingEngine(self.config_data, demo=demo, mouse=self.mouse)
        self.engine.set_paused(True)
        if demo and len(self.engine.desktop.monitors) >= 2:
            primary = self.engine.desktop.primary_monitor()
            self.engine.set_monitor(primary.index, warp=False)
            self.config_data.locked_monitor = primary.index

        if self.demo or self.screenshot_path is not None:
            self.menu.summon()
            self.menu.camera_visible = True
        else:
            self.menu.collapse()

        self._build()
        self._place_windows()
        self.engine.start()
        self.hotkeys = HotkeyListener(
            self._hotkey_toggle,
            self._hotkey_cycle_monitor,
            self._hotkey_summon,
        )
        self.hotkeys.start()
        self.after(30, self._tick)
        if self.screenshot_path is not None:
            self.after(int(self.screenshot_delay * 1000), self._capture_screenshot)

    def _build(self) -> None:
        if not self.stage:
            self.overrideredirect(True)
            self.attributes("-topmost", True)
        self.canvas = tk.Canvas(self, bg=DESK if self.stage else FROST, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self._on_down)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_up)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Button-4>", lambda e: self._scroll_apps(-1))
        self.canvas.bind("<Button-5>", lambda e: self._scroll_apps(1))

        self.camera_win = tk.Toplevel(self)
        self.camera_win.title("AirMenu Camera")
        self.camera_win.configure(bg=FROST)
        self.camera_win.attributes("-topmost", True)
        self.camera_win.protocol("WM_DELETE_WINDOW", self._hide_camera)
        self.camera_canvas = tk.Canvas(
            self.camera_win, width=320, height=214, bg="#2A2723", highlightthickness=0, bd=0
        )
        self.camera_canvas.pack(padx=8, pady=8)
        if not self.menu.camera_visible:
            self.camera_win.withdraw()

    def _place_windows(self) -> None:
        self.update_idletasks()
        sw = max(self.winfo_screenwidth(), 1280)
        sh = max(self.winfo_screenheight(), 720)
        if self.stage:
            width = min(1600, sw - 40)
            height = min(960, sh - 60)
            x = max((sw - width) // 2, 0)
            y = max((sh - height) // 2, 0)
            self.geometry(f"{width}x{height}+{x}+{y}")
            self.camera_win.geometry(f"336x230+{x + 28}+{y + height - 270}")
        else:
            self._place_overlay()
            self.camera_win.geometry(f"336x230+28+{sh - 280}")

    def _place_overlay(self) -> None:
        sw = max(self.winfo_screenwidth(), 800)
        sh = max(self.winfo_screenheight(), 600)
        if self.menu.open:
            x = sw - MENU_W - 22
            y = max((sh - MENU_H) // 2, 16)
            self.geometry(f"{MENU_W}x{MENU_H}+{x}+{y}")
        else:
            x = sw - ORB - 18
            y = max((sh - ORB) // 2, 16)
            self.geometry(f"{ORB}x{ORB}+{x}+{y}")

    def _hide_camera(self) -> None:
        self.menu.camera_visible = False
        self.camera_win.withdraw()

    def _hotkey_toggle(self) -> None:
        self.after(0, self._toggle_pause)

    def _hotkey_cycle_monitor(self) -> None:
        self.after(0, self._cycle_monitor)

    def _hotkey_summon(self) -> None:
        self.after(0, self._toggle_menu)

    def _toggle_pause(self) -> None:
        self.engine.toggle_paused()
        self._chime()

    def _cycle_monitor(self) -> None:
        index = self.engine.cycle_monitor()
        self.config_data.locked_monitor = index
        self._queue_save()
        self._toast_msg(f"Display {index}")

    def _toggle_menu(self) -> None:
        opened = self.menu.toggle()
        if opened:
            self.menu.panel = "apps"
            self._refresh_windows(force=True)
            self._chime()
        if not self.stage:
            self._place_overlay()

    def _summon_menu(self) -> None:
        self.menu.summon()
        self._refresh_windows(force=True)
        self._chime()
        if not self.stage:
            self._place_overlay()

    def _collapse_menu(self) -> None:
        self.menu.collapse()
        if not self.stage:
            self._place_overlay()

    def _chime(self) -> None:
        if not self.config_data.sound_enabled or sys.platform != "win32":
            return
        try:
            import winsound

            winsound.MessageBeep(winsound.MB_OK)
        except Exception:
            pass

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

    def _refresh_windows(self, *, force: bool = False) -> None:
        now = time.perf_counter()
        if not force and now - self._windows_at < 1.0:
            return
        own = []
        try:
            own.append(int(self.winfo_id()))
            own.append(int(self.camera_win.winfo_id()))
        except Exception:
            pass
        self._open_windows = list_open_windows(demo=self.demo or sys.platform != "win32", own_hwnds=own)
        self._windows_at = now

    def _tick(self) -> None:
        if self._closing:
            return
        preview = self.engine.snapshot()
        if preview.swipe_summon:
            self._toggle_menu()
        if preview.monitor_index:
            self.config_data.locked_monitor = preview.monitor_index
        if self.menu.open and self.menu.panel == "apps":
            self._refresh_windows()
        self._draw(preview)
        self._draw_camera(preview)
        self.after(33, self._tick)

    def _draw(self, preview) -> None:
        self.canvas.delete("all")
        self._hits.clear()
        width = max(self.canvas.winfo_width(), 1)
        height = max(self.canvas.winfo_height(), 1)
        if self.stage:
            self._draw_stage(preview, width, height)
            menu_x = width - MENU_W - 28
            menu_y = max((height - MENU_H) // 2, 18)
            if self.menu.open:
                self._draw_menu(preview, menu_x, menu_y)
            else:
                self._draw_orb(width - ORB - 22, height // 2 - ORB // 2)
        else:
            if self.menu.open:
                self._draw_menu(preview, 0, 0)
            else:
                self._draw_orb(0, 0)
        self._draw_ripples()
        if self._toast and time.perf_counter() < self._toast_until:
            self._draw_toast(width, height)

    def _draw_stage(self, preview, width: int, height: int) -> None:
        self.canvas.create_rectangle(0, 0, width, height, fill=DESK, outline="")
        self.canvas.create_rectangle(0, 0, width, 54, fill="#D8D1C4", outline="")
        self.canvas.create_text(
            28, 28, text="AirMenu  ·  hand desktop", fill=INK, anchor="w", font=(FAMILY, 16, "bold")
        )
        status = "PAUSED" if preview.os_paused else "LIVE"
        color = AMBER if preview.os_paused else OK
        self.canvas.create_text(
            width - 28,
            28,
            text=f"{status}   {preview.fps:4.1f} FPS   MON {preview.monitor_index}",
            fill=color,
            anchor="e",
            font=(FAMILY, 12, "bold"),
        )
        desktop = preview.desktop or self.engine.desktop
        tile_w = 210
        tile_h = 118
        gap = 18
        total = len(desktop.monitors) * tile_w + max(len(desktop.monitors) - 1, 0) * gap
        left = 28
        top = 78
        for i, monitor in enumerate(desktop.monitors):
            x = left + i * (tile_w + gap)
            active = monitor.index == preview.monitor_index
            self.canvas.create_rectangle(
                x, top, x + tile_w, top + tile_h, fill=WHITE, outline=GOLD if active else SILVER, width=2
            )
            self.canvas.create_text(
                x + 14, top + 22, text=monitor.label, fill=INK, anchor="w", font=(FAMILY, 12, "bold")
            )
            self.canvas.create_text(
                x + 14,
                top + 48,
                text=f"{monitor.width}×{monitor.height}",
                fill=MUTED,
                anchor="w",
                font=(FAMILY, 11),
            )
            origin = "primary" if monitor.primary else f"origin {monitor.x},{monitor.y}"
            self.canvas.create_text(x + 14, top + 72, text=origin, fill=MUTED, anchor="w", font=(FAMILY, 11))
            if active:
                self.canvas.create_text(
                    x + 14, top + 96, text="active display", fill=GOLD_DEEP, anchor="w", font=(FAMILY, 10, "bold")
                )
        _ = total
        # Soft desktop cards so the floating menu reads as an overlay.
        self.canvas.create_rectangle(28, 220, 430, 430, fill=WHITE, outline=SILVER, width=1)
        self.canvas.create_text(48, 248, text="Open windows", fill=INK, anchor="w", font=(FAMILY, 13, "bold"))
        for i, window in enumerate(self._open_windows[:5]):
            self.canvas.create_text(
                48, 280 + i * 26, text=window.title, fill=MUTED, anchor="w", font=(FAMILY, 11)
            )
        if preview.scrolling:
            self.canvas.create_text(
                48, 456, text="Two-finger scroll", fill=GOLD_DEEP, anchor="w", font=(FAMILY, 12, "bold")
            )
        if preview.cursor is not None:
            self._draw_stage_reticle(preview, width, height)

    def _draw_stage_reticle(self, preview, width: int, height: int) -> None:
        hud = preview.hud_cursor
        if hud is None:
            return
        x = 80 + hud[0] * min(520, width * 0.38)
        y = 500 + hud[1] * 180
        color = AMBER if preview.cursor_locked or preview.left_pinch else GOLD_DEEP
        radius = 18 - 8 * preview.pinch_percent
        self.canvas.create_oval(x - radius, y - radius, x + radius, y + radius, outline=color, width=2)
        self.canvas.create_oval(x - 4, y - 4, x + 4, y + 4, fill=color, outline="")

    def _draw_orb(self, x: float, y: float) -> None:
        self.canvas.create_oval(x + 2, y + 4, x + ORB + 2, y + ORB + 4, fill="#C8C0B2", outline="")
        self.canvas.create_oval(x, y, x + ORB, y + ORB, fill=FROST, outline=GOLD, width=2)
        self.canvas.create_oval(x + 16, y + 16, x + ORB - 16, y + ORB - 16, outline=GOLD, width=2)
        self.canvas.create_text(x + ORB / 2, y + ORB / 2, text="A", fill=GOLD_DEEP, font=(FAMILY, 16, "bold"))
        self._hit(x, y, x + ORB, y + ORB, "summon", None)

    def _draw_menu(self, preview, x: float, y: float) -> None:
        # Soft shadow and frosted card.
        self.canvas.create_rectangle(x + 6, y + 8, x + MENU_W + 6, y + MENU_H + 8, fill="#B7B0A2", outline="")
        self.canvas.create_rectangle(x, y, x + MENU_W, y + MENU_H, fill=FROST, outline=SILVER, width=1)
        self.canvas.create_rectangle(x, y, x + RAIL_W, y + MENU_H, fill=PEARL, outline="")
        self.canvas.create_line(x + RAIL_W, y + 12, x + RAIL_W, y + MENU_H - 12, fill=LINE)
        self.canvas.create_text(
            x + RAIL_W / 2, y + 22, text="AIR", fill=GOLD_DEEP, font=(FAMILY, 9, "bold")
        )
        for index, (panel, label) in enumerate(RAIL_ITEMS):
            cy = y + 62 + index * 78
            cx = x + RAIL_W / 2
            active = self.menu.panel == panel or (panel == "camera" and self.menu.camera_visible)
            fill = GOLD if active else WHITE
            outline = GOLD_DEEP if active else SILVER
            text = WHITE if active else INK
            self.canvas.create_oval(cx - 24, cy - 24, cx + 24, cy + 24, fill=fill, outline=outline, width=2)
            self._draw_rail_icon(panel, cx, cy - 2, text)
            self.canvas.create_text(cx, cy + 34, text=label, fill=GOLD_DEEP if active else MUTED, font=(FAMILY, 8))
            self._hit(cx - 28, cy - 28, cx + 28, cy + 40, "rail", panel)

        px = x + RAIL_W
        self._draw_panel(preview, px, y, PANEL_W, MENU_H)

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
            self.canvas.create_polygon(cx, cy - 9, cx + 7, cy + 1, cx + 2, cy + 1, cx + 4, cy + 9, cx - 6, cy - 1, cx - 1, cy - 1, fill=color, outline="")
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
            "actions": "Quick actions",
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
        footer = "Swipe down  ·  F7 menu  ·  F8 pause"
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
            f"Pinch    {preview.pinch_percent * 100:4.0f}%",
            f"Lock     {'yes' if preview.cursor_locked else 'no'}",
            f"Scroll   {'yes' if preview.scrolling else 'no'}",
            f"Touch    {'on' if self.config_data.touch_mode else 'off'}",
            f"Anchor   {self.config_data.anchor_mode}",
        ]
        for i, line in enumerate(lines):
            self.canvas.create_text(x + 22, y + 140 + i * 26, text=line, fill=INK, anchor="w", font=(FAMILY, 11))
        self._toggle_row(x, y + 340, w, "Touch mode", self.config_data.touch_mode, "touch")
        self._toggle_row(x, y + 382, w, "Two-finger scroll", self.config_data.scroll_enabled, "scroll")
        self._toggle_row(x, y + 424, w, "Menu sounds", self.config_data.sound_enabled, "sound")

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
        actions = (
            ("play_pause", "Play / Pause"),
            ("vol_up", "Volume up"),
            ("vol_down", "Volume down"),
            ("mute", "Mute"),
            ("alt_tab", "Alt + Tab"),
            ("show_desktop", "Show desktop"),
        )
        for i, (action, label) in enumerate(actions):
            ry = y + 70 + i * 48
            self.canvas.create_rectangle(x + 18, ry, x + w - 18, ry + 40, fill=ROW, outline=LINE)
            self.canvas.create_text(x + w / 2, ry + 20, text=label, fill=INK, font=(FAMILY, 12))
            self._hit(x + 18, ry, x + w - 18, ry + 40, "action", action)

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
            top = y + 68 + i * 62
            self.canvas.create_text(x + 18, top, text=f"{label}  {value:.2f}", fill=INK, anchor="w", font=(FAMILY, 10))
            track_y = top + 24
            self.canvas.create_rectangle(x + 18, track_y, x + w - 18, track_y + 8, fill=SILVER, outline="")
            frac = 0.0 if hi <= lo else (value - lo) / (hi - lo)
            knob_x = x + 18 + frac * (w - 36)
            self.canvas.create_oval(knob_x - 8, track_y - 6, knob_x + 8, track_y + 14, fill=GOLD, outline=GOLD_DEEP)
            self._hit(x + 18, track_y - 10, x + w - 18, track_y + 18, "slider", key)
        self._toggle_row(x, y + 330, w, "Pre-pinch lock", self.config_data.pinch_lock, "pinch_lock")
        anchor = "Palm / knuckle" if self.config_data.anchor_mode == ANCHOR_PALM else "Index fingertip"
        self.canvas.create_rectangle(x + 18, y + 378, x + w - 18, y + 416, fill=ROW, outline=LINE)
        self.canvas.create_text(x + 30, y + 397, text=f"Anchor  ·  {anchor}", fill=INK, anchor="w", font=(FAMILY, 11))
        self._hit(x + 18, y + 378, x + w - 18, y + 416, "anchor", None)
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
            self.camera_win.deiconify()
        self.camera_canvas.delete("all")
        frame = preview.frame_bgr
        if frame is None:
            self.camera_canvas.create_text(160, 107, text="Starting camera…", fill=WHITE, font=(FAMILY, 11))
            return
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = Image.fromarray(rgb).resize((320, 214))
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

    def _on_wheel(self, event) -> None:
        if self.menu.panel != "apps":
            return
        self._scroll_apps(-1 if event.delta > 0 else 1)

    def _scroll_apps(self, delta: int) -> None:
        if self.menu.panel != "apps":
            return
        self._apps_scroll = max(0, self._apps_scroll + int(delta))

    def _apply_slider(self, key: str, canvas_x: float) -> None:
        # Slider tracks sit in the panel; map against the current menu origin.
        width = max(self.canvas.winfo_width(), 1)
        if self.stage:
            menu_x = width - MENU_W - 28
            left = menu_x + RAIL_W + 18
            right = menu_x + MENU_W - 18
        else:
            left = RAIL_W + 18
            right = MENU_W - 18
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
        if action == "summon":
            self._summon_menu()
            return
        if action == "rail":
            panel = str(payload)
            if panel == "close":
                self._collapse_menu()
                return
            if panel == "camera":
                self.menu.camera_visible = not self.menu.camera_visible
                self.menu.panel = "camera"
                self.menu.open = True
            else:
                self.menu.select(panel)
            if panel == "apps":
                self._refresh_windows(force=True)
            if not self.stage:
                self._place_overlay()
            return
        if action == "focus":
            focus_window(int(payload), demo=self.demo or sys.platform != "win32", log=self.app_log)
            title = next((item.title for item in self._open_windows if item.hwnd == int(payload)), "Window")
            self._toast_msg(f"Switched to {title}")
            return
        if action == "launch":
            launch_app(str(payload), demo=self.demo or sys.platform != "win32", log=self.app_log)
            self._toast_msg("Launching app")
            return
        if action == "unpin":
            self.config_data.pinned_apps = remove_pinned_app(self.config_data.pinned_apps, str(payload))
            self._queue_save()
            self._toast_msg("Removed pin")
            return
        if action == "add_app":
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
            self._queue_save()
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
            self.menu.camera_visible = not self.menu.camera_visible
            return
        if action == "next_camera":
            self._cameras = list_cameras() or [0]
            try:
                pos = self._cameras.index(self.config_data.camera_index)
            except ValueError:
                pos = -1
            self.config_data.camera_index = self._cameras[(pos + 1) % len(self._cameras)]
            self._queue_save()
            return
        if action == "monitor_mode":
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
            self._toast_msg(f"Display {index}")
            return
        if action == "action":
            self.actions.run(str(payload))
            self._toast_msg(str(payload).replace("_", " "))

    def _add_app(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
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
        self.menu.camera_visible = True
        self._refresh_windows(force=True)
        preview = self.engine.snapshot()
        self._draw(preview)
        self._draw_camera(preview)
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
