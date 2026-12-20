"""Stark / JARVIS-style holographic desktop interface."""

from __future__ import annotations

import argparse
import math
import sys
import tkinter as tk
from pathlib import Path

import customtkinter as ctk
import cv2
from PIL import Image, ImageTk

from hand_mouse.camera import list_cameras
from hand_mouse.config import (
    ANCHOR_CHOICES,
    MONITOR_CHOICES,
    AppConfig,
    default_config_path,
    load_config,
    save_config,
)
from hand_mouse.engine import TrackingEngine
from hand_mouse.hotkeys import HotkeyListener
from hand_mouse.landmarks import ANCHOR_INDEX, ANCHOR_PALM
from hand_mouse.monitors import MONITOR_EDGE_JUMP, MONITOR_LOCK, MONITOR_SPAN
from hand_mouse.mouse_backend import create_mouse_backend
from hand_mouse.playground import HoloPlayground


CYAN = "#00E5FF"
CYAN_SOFT = "#38BDF8"
AMBER = "#F59E0B"
OBSIDIAN = "#050814"
NAVY = "#07111F"
PANEL = "#0B1728"
TEXT = "#D7F7FF"
MUTED = "#7FA4B8"


class HandMouseApp(ctk.CTk):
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
        self._tick_angle = 0.0
        self._last_left_pinch = False
        self._mouse_dragging = False
        self.playground = HoloPlayground()
        self._cards_placed = False

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.title("Hand Mouse Controller")
        self.geometry("1480x920")
        self.minsize(1280, 800)
        self.configure(fg_color=OBSIDIAN)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.mouse = create_mouse_backend(demo=demo)
        self.engine = TrackingEngine(self.config_data, demo=demo, mouse=self.mouse)
        # OS takeover stays paused until Start. Demo still tracks the HUD hand.
        self.engine.set_paused(True)
        if demo and len(self.engine.desktop.monitors) >= 2:
            self.config_data.monitor_mode = self.config_data.monitor_mode or MONITOR_EDGE_JUMP
            primary = self.engine.desktop.primary_monitor()
            self.engine.set_monitor(primary.index)
            self.config_data.locked_monitor = primary.index

        self._build()
        self._refresh_cameras()
        self._sync_controls_from_config()
        self.engine.start()
        self.hotkeys = HotkeyListener(self._hotkey_toggle, self._hotkey_cycle_monitor)
        self.hotkeys.start()
        self.after(30, self._tick)
        if self.screenshot_path is not None:
            self.after(int(self.screenshot_delay * 1000), self._capture_screenshot)

    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)
        self.grid_rowconfigure(1, weight=1)

        top = ctk.CTkFrame(self, fg_color=NAVY, corner_radius=0, height=64)
        top.grid(row=0, column=0, columnspan=2, sticky="ew")
        top.grid_propagate(False)
        ctk.CTkLabel(
            top,
            text="STARK  ·  HAND INTERFACE",
            font=ctk.CTkFont(family="Consolas", size=20, weight="bold"),
            text_color=CYAN,
        ).pack(side="left", padx=22)
        self.status_badge = ctk.CTkLabel(
            top,
            text="  STANDBY  ",
            font=ctk.CTkFont(family="Consolas", size=13, weight="bold"),
            fg_color="#132033",
            text_color=AMBER,
            corner_radius=999,
            padx=12,
            pady=4,
        )
        self.status_badge.pack(side="right", padx=18)
        self.fps_label = ctk.CTkLabel(top, text="0.0 FPS", text_color=CYAN_SOFT, font=ctk.CTkFont(family="Consolas", size=13))
        self.fps_label.pack(side="right", padx=8)

        stage = ctk.CTkFrame(self, fg_color=OBSIDIAN, corner_radius=0)
        stage.grid(row=1, column=0, sticky="nsew")
        stage.grid_rowconfigure(0, weight=1)
        stage.grid_columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(stage, bg=OBSIDIAN, highlightthickness=0, bd=0)
        self.canvas.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        self.canvas.bind("<Button-1>", self._on_canvas_down)
        self.canvas.bind("<B1-Motion>", self._on_canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_canvas_up)

        self.drawer = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=0, width=340)
        self.drawer.grid(row=1, column=1, sticky="nsew")
        self.drawer.grid_propagate(False)
        self._build_drawer()
        self._set_drawer_open(self.config_data.calibration_open)

    def _build_drawer(self) -> None:
        ctk.CTkLabel(
            self.drawer,
            text="CALIBRATION HUD",
            font=ctk.CTkFont(family="Consolas", size=16, weight="bold"),
            text_color=CYAN,
        ).pack(anchor="w", padx=18, pady=(18, 8))

        self.start_button = ctk.CTkButton(
            self.drawer,
            text="ENGAGE OS LINK",
            height=40,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="#0E7490",
            hover_color="#0891B2",
            command=self._toggle_pause,
        )
        self.start_button.pack(fill="x", padx=18, pady=(0, 8))
        ctk.CTkLabel(
            self.drawer,
            text="F8 / Ctrl+Shift+Space pause   ·   F9 cycle display",
            text_color=MUTED,
            font=ctk.CTkFont(size=11),
        ).pack(anchor="w", padx=18, pady=(0, 10))

        self.camera_menu = ctk.CTkOptionMenu(
            self.drawer,
            values=["Camera 0"],
            command=self._on_camera,
            fg_color="#102033",
            button_color="#16324A",
        )
        self._labeled("Camera")
        self.camera_menu.pack(fill="x", padx=18, pady=(0, 8))

        self.mirror_switch = ctk.CTkSwitch(self.drawer, text="Mirror camera", command=self._on_settings_changed, progress_color=CYAN)
        self.mirror_switch.pack(anchor="w", padx=18, pady=(2, 6))
        self.lock_switch = ctk.CTkSwitch(self.drawer, text="Pre-pinch cursor lock", command=self._on_settings_changed, progress_color=AMBER)
        self.lock_switch.pack(anchor="w", padx=18, pady=(2, 10))

        self._labeled("Cursor anchor")
        self.anchor_menu = ctk.CTkOptionMenu(
            self.drawer,
            values=[label for _key, label in ANCHOR_CHOICES],
            command=lambda _v: self._on_settings_changed(),
            fg_color="#102033",
            button_color="#16324A",
        )
        self.anchor_menu.pack(fill="x", padx=18, pady=(0, 8))

        self._labeled("Monitor mode")
        self.monitor_menu = ctk.CTkOptionMenu(
            self.drawer,
            values=[label for _key, label in MONITOR_CHOICES],
            command=lambda _v: self._on_settings_changed(),
            fg_color="#102033",
            button_color="#16324A",
        )
        self.monitor_menu.pack(fill="x", padx=18, pady=(0, 8))

        self.margin_slider = self._slider_row("Active zone margin", 0.02, 0.35)
        self.smooth_slider = self._slider_row("Smoothing", 0.0, 1.0)
        self.dead_slider = self._slider_row("Dead zone", 0.0, 1.0)
        self.pinch_slider = self._slider_row("Pinch sensitivity", 0.0, 1.0)

        ctk.CTkLabel(
            self.drawer,
            text="Palm anchor + approach lock keep\nthe cursor still while you pinch.",
            justify="left",
            text_color=MUTED,
            font=ctk.CTkFont(size=12),
        ).pack(anchor="w", padx=18, pady=(8, 12))

    def _labeled(self, text: str) -> None:
        ctk.CTkLabel(self.drawer, text=text, text_color=TEXT).pack(anchor="w", padx=18)

    def _slider_row(self, label: str, low: float, high: float) -> ctk.CTkSlider:
        wrap = ctk.CTkFrame(self.drawer, fg_color="transparent")
        wrap.pack(fill="x", padx=18, pady=(2, 4))
        row = ctk.CTkFrame(wrap, fg_color="transparent")
        row.pack(fill="x")
        ctk.CTkLabel(row, text=label, text_color=TEXT).pack(side="left")
        value = ctk.CTkLabel(row, text="", text_color=CYAN_SOFT)
        value.pack(side="right")
        slider = ctk.CTkSlider(
            wrap,
            from_=low,
            to=high,
            number_of_steps=100,
            command=lambda _v: self._on_settings_changed(),
            progress_color=CYAN,
            button_color=CYAN,
        )
        slider.pack(fill="x", pady=(4, 0))
        slider._value_label = value  # type: ignore[attr-defined]
        return slider

    def _set_drawer_open(self, opened: bool) -> None:
        self.config_data.calibration_open = bool(opened)
        if opened:
            self.drawer.grid()
        else:
            self.drawer.grid_remove()

    def _refresh_cameras(self) -> None:
        if self.demo:
            self.camera_menu.configure(values=["Demo feed"])
            self.camera_menu.set("Demo feed")
            return
        cameras = list_cameras() or [self.config_data.camera_index]
        values = [f"Camera {index}" for index in cameras]
        self.camera_menu.configure(values=values)
        current = f"Camera {self.config_data.camera_index}"
        self.camera_menu.set(current if current in values else values[0])

    def _sync_controls_from_config(self) -> None:
        cfg = self.config_data
        (self.mirror_switch.select if cfg.mirror else self.mirror_switch.deselect)()
        (self.lock_switch.select if cfg.pinch_lock else self.lock_switch.deselect)()
        self.margin_slider.set(cfg.active_zone_margin)
        self.smooth_slider.set(cfg.smoothing)
        self.dead_slider.set(cfg.dead_zone)
        self.pinch_slider.set(cfg.pinch_sensitivity)
        anchor_label = dict(ANCHOR_CHOICES).get(cfg.anchor_mode, ANCHOR_CHOICES[0][1])
        self.anchor_menu.set(anchor_label)
        mode_label = dict(MONITOR_CHOICES).get(cfg.monitor_mode, MONITOR_CHOICES[0][1])
        self.monitor_menu.set(mode_label)
        self._update_slider_labels()
        self._update_pause_button()

    def _update_slider_labels(self) -> None:
        self.margin_slider._value_label.configure(text=f"{self.margin_slider.get():.2f}")  # type: ignore[attr-defined]
        self.smooth_slider._value_label.configure(text=f"{self.smooth_slider.get():.2f}")  # type: ignore[attr-defined]
        self.dead_slider._value_label.configure(text=f"{self.dead_slider.get():.2f}")  # type: ignore[attr-defined]
        self.pinch_slider._value_label.configure(text=f"{self.pinch_slider.get():.2f}")  # type: ignore[attr-defined]

    def _choice_key(self, label: str, choices: tuple[tuple[str, str], ...], fallback: str) -> str:
        for key, text in choices:
            if text == label:
                return key
        return fallback

    def _read_controls(self) -> AppConfig:
        camera_index = self.config_data.camera_index
        if not self.demo:
            try:
                camera_index = int(self.camera_menu.get().split()[-1])
            except (ValueError, IndexError):
                camera_index = 0
        return AppConfig(
            camera_index=camera_index,
            mirror=bool(self.mirror_switch.get()),
            active_zone_margin=float(self.margin_slider.get()),
            smoothing=float(self.smooth_slider.get()),
            dead_zone=float(self.dead_slider.get()),
            pinch_sensitivity=float(self.pinch_slider.get()),
            start_paused=True,
            anchor_mode=self._choice_key(self.anchor_menu.get(), ANCHOR_CHOICES, ANCHOR_PALM),
            pinch_lock=bool(self.lock_switch.get()),
            monitor_mode=self._choice_key(self.monitor_menu.get(), MONITOR_CHOICES, MONITOR_EDGE_JUMP),
            locked_monitor=self.config_data.locked_monitor,
            calibration_open=self.config_data.calibration_open,
        ).clamp()

    def _on_camera(self, _value: str) -> None:
        self._on_settings_changed()

    def _on_settings_changed(self) -> None:
        self._update_slider_labels()
        opened = self.config_data.calibration_open
        locked = self.config_data.locked_monitor
        self.config_data = self._read_controls()
        self.config_data.calibration_open = opened
        self.config_data.locked_monitor = locked
        self.engine.update_config(self.config_data)
        self._schedule_save()

    def _schedule_save(self) -> None:
        if self._save_job is not None:
            self.after_cancel(self._save_job)
        self._save_job = self.after(250, self._save_now)

    def _save_now(self) -> None:
        self._save_job = None
        try:
            save_config(self.config_data, self.config_path)
        except OSError:
            pass

    def _toggle_pause(self) -> None:
        self.engine.toggle_paused()
        self._update_pause_button()

    def _hotkey_toggle(self) -> None:
        self.after(0, self._toggle_pause)

    def _hotkey_cycle_monitor(self) -> None:
        self.after(0, self._cycle_monitor)

    def _cycle_monitor(self) -> None:
        index = self.engine.cycle_monitor()
        self.config_data.locked_monitor = index
        if self.config_data.monitor_mode == MONITOR_SPAN:
            self.config_data.monitor_mode = MONITOR_EDGE_JUMP
            self.monitor_menu.set(dict(MONITOR_CHOICES)[MONITOR_EDGE_JUMP])
            self.engine.update_config(self.config_data)
        self.playground.last_action = f"DISPLAY MON {index}"
        self._schedule_save()

    def _select_monitor(self, index: int) -> None:
        self.config_data.locked_monitor = index
        self.config_data.monitor_mode = MONITOR_LOCK
        self.monitor_menu.set(dict(MONITOR_CHOICES)[MONITOR_LOCK])
        self.engine.set_monitor(index)
        self.engine.update_config(self.config_data)
        self.playground.last_action = f"LOCK MON {index}"
        self._schedule_save()

    def _update_pause_button(self) -> None:
        if self.engine.paused:
            self.start_button.configure(text="ENGAGE OS LINK", fg_color="#0E7490", hover_color="#0891B2")
        else:
            self.start_button.configure(text="PAUSE OS LINK", fg_color="#B45309", hover_color="#D97706")

    def _workspace_point(self, preview) -> tuple[float, float] | None:
        if preview.hud_cursor is None:
            return None
        width = max(self.canvas.winfo_width(), 1)
        height = max(self.canvas.winfo_height(), 1)
        ux, uy = preview.hud_cursor
        return 40 + ux * (width - 80), 70 + uy * (height - 140)

    def _handle_hand_hud(self, preview) -> None:
        point = self._workspace_point(preview)
        pinching = preview.left_pinch
        if point is None:
            if self.playground.dragging_id and not self._mouse_dragging:
                self.playground.end_drag()
            self._last_left_pinch = pinching
            return
        px, py = point
        if pinching and not self._last_left_pinch:
            tile = self.playground.tile_at(px, py)
            button = self.playground.button_at(px, py)
            if tile is not None:
                self._select_monitor(tile.index)
            elif button is not None:
                self._activate_button(button.button_id)
            elif self.playground.accuracy_active:
                self.playground.register_accuracy_shot(px, py)
            else:
                self.playground.begin_drag(px, py)
        elif pinching and self.playground.dragging_id:
            self.playground.drag_to(px, py, self._card_bounds())
        elif (not pinching) and self._last_left_pinch and not self._mouse_dragging:
            self.playground.end_drag()
        self._last_left_pinch = pinching

    def _activate_button(self, button_id: str) -> None:
        if button_id == "takeover":
            self._toggle_pause()
            self.playground.last_action = "OS LINK TOGGLED"
        elif button_id == "monitors":
            self._cycle_monitor()
        elif button_id == "calibrate":
            self._set_drawer_open(not self.config_data.calibration_open)
            self.playground.last_action = "CALIBRATION " + ("OPEN" if self.config_data.calibration_open else "CLOSED")
            self._schedule_save()
        elif button_id == "accuracy":
            self.playground.accuracy_active = not self.playground.accuracy_active
            self.playground.last_action = "PINCH TEST " + ("ARMED" if self.playground.accuracy_active else "CLEARED")

    def _card_bounds(self) -> tuple[float, float, float, float]:
        return (16.0, 56.0, float(max(self.canvas.winfo_width() - 16, 200)), float(max(self.canvas.winfo_height() - 16, 200)))

    def _on_canvas_down(self, event) -> None:
        tile = self.playground.tile_at(event.x, event.y)
        button = self.playground.button_at(event.x, event.y)
        if tile is not None:
            self._select_monitor(tile.index)
            return
        if button is not None:
            self._activate_button(button.button_id)
            return
        if self.playground.accuracy_active:
            self.playground.register_accuracy_shot(event.x, event.y)
        if self.playground.begin_drag(event.x, event.y):
            self._mouse_dragging = True

    def _on_canvas_drag(self, event) -> None:
        if self._mouse_dragging:
            self.playground.drag_to(event.x, event.y, self._card_bounds())

    def _on_canvas_up(self, _event) -> None:
        if self._mouse_dragging:
            self.playground.end_drag()
        self._mouse_dragging = False

    def _tick(self) -> None:
        if self._closing:
            return
        preview = self.engine.snapshot()
        self._handle_hand_hud(preview)
        self._update_pause_button()
        status = "OS LINK" if not preview.os_paused else "STANDBY"
        if preview.left_pinch:
            status = "LEFT PINCH"
        elif preview.right_pinch:
            status = "RIGHT PINCH"
        if preview.cursor_locked:
            status = "PRE-PINCH LOCK"
        color = AMBER if preview.os_paused or preview.cursor_locked else CYAN
        self.status_badge.configure(text=f"  {status}  ", text_color=color)
        self.fps_label.configure(text=f"{preview.fps:.1f} FPS")
        self._draw_hud(preview)
        self._tick_angle = (self._tick_angle + 4.5) % 360.0
        self.after(16, self._tick)

    def _draw_hud(self, preview) -> None:
        canvas = self.canvas
        canvas.delete("all")
        width = max(canvas.winfo_width(), 800)
        height = max(canvas.winfo_height(), 600)
        self._draw_grid(width, height)
        self._draw_brackets(width, height)

        # Camera viewport sits above the monitor tiles and holo cards.
        vx, vy = 28, 22
        vw = min(820, width - 340)
        vh = min(500, height - 280)
        canvas.create_rectangle(vx, vy, vx + vw, vy + vh, outline=CYAN, width=2)
        if preview.frame_bgr is not None:
            rgb = cv2.cvtColor(preview.frame_bgr, cv2.COLOR_BGR2RGB)
            image = Image.fromarray(rgb).resize((vw - 8, vh - 8), Image.Resampling.LANCZOS)
            self._preview_photo = ImageTk.PhotoImage(image)
            canvas.create_image(vx + 4, vy + 4, image=self._preview_photo, anchor="nw")

        desktop = preview.desktop or self.engine.desktop
        tile_y = vy + vh + 14
        self.playground.layout_tiles(desktop.monitors, preview.monitor_index, origin=(28.0, float(tile_y)))
        card_y = tile_y + 48
        if not self._cards_placed:
            for index, card in enumerate(self.playground.cards):
                card.y = float(card_y)
                card.x = 28.0 + index * (card.w + 18)
            self._cards_placed = True
        self._place_buttons(width, height)
        self._update_card_text(preview)
        self._draw_cards()
        self._draw_tiles()
        self._draw_buttons()
        self._draw_edge_charge(preview, vx, vy, vw, vh)
        self._draw_telemetry(preview, width)
        self._draw_reticle(preview)
        if self.playground.accuracy_active:
            tx, ty = self.playground.accuracy_target
            canvas.create_oval(tx - 26, ty - 26, tx + 26, ty + 26, outline=AMBER, width=2)
            canvas.create_text(tx, ty + 40, text="PINCH TARGET", fill=AMBER, font=("Consolas", 11, "bold"))

        canvas.create_text(
            36,
            height - 22,
            text=self.playground.last_action,
            fill=CYAN_SOFT,
            anchor="w",
            font=("Consolas", 12, "bold"),
        )
        model = preview.error or preview.model_status
        canvas.create_text(width - 24, height - 22, text=model, fill=MUTED, anchor="e", font=("Consolas", 11))

    def _place_buttons(self, width: int, height: int) -> None:
        x = width - 88
        ys = [250, 350, 450, 550]
        for button, y in zip(self.playground.buttons, ys):
            button.x = x
            button.y = min(y, height - 80)

    def _update_card_text(self, preview) -> None:
        cursor = preview.cursor or (0, 0)
        for card in self.playground.cards:
            if card.card_id == "telemetry":
                card.lines = [
                    f"X  {cursor[0]:4d}    Y  {cursor[1]:4d}",
                    f"MON {preview.monitor_index}   {preview.monitor_mode.replace('_', ' ').upper()}",
                    f"PINCH {preview.pinch_percent * 100:5.1f}%   LOCK {'ON' if preview.cursor_locked else 'OFF'}",
                ]
            elif card.card_id == "quick":
                card.lines = [
                    "DRAG WITH PINCH OR MOUSE",
                    "TILES LOCK A DISPLAY",
                    f"OS  {'STANDBY' if preview.os_paused else 'TAKEOVER'}",
                ]

    def _draw_grid(self, width: int, height: int) -> None:
        for x in range(0, width, 36):
            self.canvas.create_line(x, 0, x, height, fill="#0A1A2C")
        for y in range(0, height, 36):
            self.canvas.create_line(0, y, width, y, fill="#0A1A2C")

    def _draw_brackets(self, width: int, height: int) -> None:
        c = CYAN
        L = 28
        for x, y, dx, dy in ((12, 12, 1, 1), (width - 12, 12, -1, 1), (12, height - 12, 1, -1), (width - 12, height - 12, -1, -1)):
            self.canvas.create_line(x, y, x + dx * L, y, fill=c, width=2)
            self.canvas.create_line(x, y, x, y + dy * L, fill=c, width=2)

    def _draw_cards(self) -> None:
        for card in self.playground.cards:
            self.canvas.create_rectangle(card.x, card.y, card.x + card.w, card.y + card.h, outline=CYAN, width=2, fill="#081624")
            self.canvas.create_text(card.x + 12, card.y + 16, text=card.title, fill=CYAN, anchor="w", font=("Consolas", 12, "bold"))
            for i, line in enumerate(card.lines):
                self.canvas.create_text(card.x + 12, card.y + 44 + i * 22, text=line, fill=TEXT, anchor="w", font=("Consolas", 11))

    def _draw_tiles(self) -> None:
        for tile in self.playground.tiles:
            outline = AMBER if tile.active else CYAN_SOFT
            fill = "#1A1408" if tile.active else "#081624"
            self.canvas.create_rectangle(tile.x, tile.y, tile.x + tile.w, tile.y + tile.h, outline=outline, width=2, fill=fill)
            self.canvas.create_text(tile.x + tile.w / 2, tile.y + tile.h / 2, text=tile.label, fill=outline, font=("Consolas", 11, "bold"))

    def _draw_buttons(self) -> None:
        for button in self.playground.buttons:
            self.canvas.create_oval(button.x - button.r, button.y - button.r, button.x + button.r, button.y + button.r, outline=CYAN, width=2)
            self.canvas.create_oval(button.x - button.r + 8, button.y - button.r + 8, button.x + button.r - 8, button.y + button.r - 8, outline=CYAN_SOFT, width=1)
            self.canvas.create_text(button.x, button.y, text=button.label, fill=TEXT, font=("Consolas", 9, "bold"))

    def _draw_edge_charge(self, preview, vx, vy, vw, vh) -> None:
        if preview.edge_charge <= 0 or not preview.edge_direction:
            return
        charge = preview.edge_charge
        color = AMBER
        if preview.edge_direction == "left":
            self.canvas.create_rectangle(vx, vy, vx + 10, vy + vh * charge, outline="", fill=color)
        elif preview.edge_direction == "right":
            self.canvas.create_rectangle(vx + vw - 10, vy, vx + vw, vy + vh * charge, outline="", fill=color)
        elif preview.edge_direction == "up":
            self.canvas.create_rectangle(vx, vy, vx + vw * charge, vy + 10, outline="", fill=color)
        elif preview.edge_direction == "down":
            self.canvas.create_rectangle(vx, vy + vh - 10, vx + vw * charge, vy + vh, outline="", fill=color)

    def _draw_telemetry(self, preview, width: int) -> None:
        cursor = preview.cursor or (0, 0)
        lines = [
            f"X {cursor[0]:4d}",
            f"Y {cursor[1]:4d}",
            f"MON {preview.monitor_index}",
            f"PINCH {preview.pinch_percent * 100:4.0f}%",
            f"LOCK {'YES' if preview.cursor_locked else 'NO'}",
            f"{preview.fps:4.1f} FPS",
        ]
        x = width - 300
        self.canvas.create_text(x, 36, text="LIVE TELEMETRY", fill=CYAN, anchor="w", font=("Consolas", 12, "bold"))
        for i, line in enumerate(lines):
            self.canvas.create_text(x, 62 + i * 20, text=line, fill=TEXT, anchor="w", font=("Consolas", 12))

    def _draw_reticle(self, preview) -> None:
        point = self._workspace_point(preview)
        if point is None:
            return
        x, y = point
        color = AMBER if preview.cursor_locked or preview.left_pinch else CYAN
        radius = 26 - 10 * preview.pinch_percent
        self.canvas.create_oval(x - radius, y - radius, x + radius, y + radius, outline=color, width=2)
        self.canvas.create_oval(x - 8, y - 8, x + 8, y + 8, outline=color, width=1)
        angle = math.radians(self._tick_angle)
        for i in range(4):
            a = angle + i * math.pi / 2
            x1 = x + math.cos(a) * (radius + 6)
            y1 = y + math.sin(a) * (radius + 6)
            x2 = x + math.cos(a) * (radius + 16)
            y2 = y + math.sin(a) * (radius + 16)
            self.canvas.create_line(x1, y1, x2, y2, fill=color, width=2)
        self.canvas.create_line(x - 34, y, x - 14, y, fill=color)
        self.canvas.create_line(x + 14, y, x + 34, y, fill=color)
        self.canvas.create_line(x, y - 34, x, y - 14, fill=color)
        self.canvas.create_line(x, y + 14, x, y + 34, fill=color)

    def _capture_screenshot(self) -> None:
        if self.screenshot_path is None:
            return
        self.update_idletasks()
        self.update()
        path = self.screenshot_path
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            from PIL import ImageGrab

            x = self.winfo_rootx()
            y = self.winfo_rooty()
            w = self.winfo_width()
            h = self.winfo_height()
            ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(path)
        except Exception:
            preview = self.engine.snapshot()
            if preview.frame_bgr is not None:
                rgb = cv2.cvtColor(preview.frame_bgr, cv2.COLOR_BGR2RGB)
                Image.fromarray(rgb).save(path)
        self.after(400, self._on_close)

    def _on_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        try:
            self._save_now()
        except Exception:
            pass
        self.hotkeys.stop()
        self.engine.stop()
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
