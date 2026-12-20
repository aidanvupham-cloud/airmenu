"""Dark-mode CustomTkinter desktop interface."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import customtkinter as ctk
import cv2
from PIL import Image

from hand_mouse.camera import list_cameras
from hand_mouse.config import AppConfig, default_config_path, load_config, save_config
from hand_mouse.engine import TrackingEngine
from hand_mouse.gestures import GestureStatus
from hand_mouse.hotkeys import HotkeyListener
from hand_mouse.mouse_backend import create_mouse_backend


STATUS_COLORS = {
    GestureStatus.TRACKING.value: ("#143d2c", "#3dd68c"),
    GestureStatus.LEFT_CLICK.value: ("#16345c", "#6ea8ff"),
    GestureStatus.DOUBLE_CLICK.value: ("#16345c", "#8cbcff"),
    GestureStatus.DRAGGING.value: ("#3a245c", "#c4a1ff"),
    GestureStatus.RIGHT_CLICK.value: ("#4a2e12", "#ffb15a"),
    GestureStatus.PAUSED.value: ("#2a2e38", "#c5cad6"),
    GestureStatus.NO_HAND.value: ("#3a2a16", "#f0c36a"),
}

CHEAT_SHEET = (
    "Point with your index finger to move.\n"
    "Thumb + index pinch → left click\n"
    "Hold that pinch → click and drag\n"
    "Quick double pinch → double click\n"
    "Thumb + middle pinch → right click\n"
    "Ctrl+Shift+Space or F8 → pause"
)


class HandMouseApp(ctk.CTk):
    def __init__(
        self,
        *,
        demo: bool = False,
        config_path: Path | None = None,
        screenshot_path: Path | None = None,
        screenshot_delay: float = 2.4,
    ) -> None:
        super().__init__()
        self.demo = demo
        self.config_path = Path(config_path) if config_path is not None else default_config_path()
        self.screenshot_path = Path(screenshot_path) if screenshot_path else None
        self.screenshot_delay = screenshot_delay
        self.config_data = load_config(self.config_path)
        self._save_job: str | None = None
        self._preview_image = None
        self._closing = False

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.title("Hand Mouse Controller")
        self.geometry("1180x740")
        self.minsize(1040, 680)
        self.configure(fg_color="#0e1117")
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.mouse = create_mouse_backend(demo=demo)
        self.engine = TrackingEngine(self.config_data, demo=demo, mouse=self.mouse)
        # Demo mode never moves the real cursor, so start live for inspection.
        self.engine.set_paused(not demo)

        self._build()
        self._refresh_cameras()
        self._sync_controls_from_config()
        self.engine.start()
        self.hotkeys = HotkeyListener(self._hotkey_toggle)
        self.hotkeys.start()
        self.after(30, self._tick)
        if self.screenshot_path is not None:
            self.after(int(self.screenshot_delay * 1000), self._capture_screenshot)

    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)
        self.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(self, fg_color="#12161f", corner_radius=18)
        left.grid(row=0, column=0, sticky="nsew", padx=(18, 10), pady=18)
        left.grid_rowconfigure(1, weight=1)
        left.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(left, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 8))
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            header,
            text="Live hand tracking",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color="#f3f6fb",
        ).grid(row=0, column=0, sticky="w")
        self.status_badge = ctk.CTkLabel(
            header,
            text="  Paused  ",
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color="#2a2e38",
            text_color="#c5cad6",
            corner_radius=999,
            padx=12,
            pady=4,
        )
        self.status_badge.grid(row=0, column=1, sticky="e")

        self.preview_label = ctk.CTkLabel(left, text="", fg_color="#0b0d12", corner_radius=14)
        self.preview_label.grid(row=1, column=0, sticky="nsew", padx=18, pady=8)

        meta = ctk.CTkFrame(left, fg_color="transparent")
        meta.grid(row=2, column=0, sticky="ew", padx=18, pady=(4, 16))
        meta.grid_columnconfigure(1, weight=1)
        self.fps_label = ctk.CTkLabel(meta, text="0.0 FPS", text_color="#9aa6b8")
        self.fps_label.grid(row=0, column=0, sticky="w")
        self.model_label = ctk.CTkLabel(
            meta,
            text="Starting…",
            text_color="#9aa6b8",
            anchor="e",
        )
        self.model_label.grid(row=0, column=1, sticky="e")

        right = ctk.CTkFrame(self, fg_color="#151a24", corner_radius=18, width=390)
        right.grid(row=0, column=1, sticky="nsew", padx=(10, 18), pady=18)
        right.grid_propagate(False)
        right.configure(width=390)

        ctk.CTkLabel(
            right,
            text="Hand Mouse",
            font=ctk.CTkFont(size=24, weight="bold"),
            text_color="#f3f6fb",
        ).pack(anchor="w", padx=20, pady=(20, 2))
        subtitle = "Webcam cursor control for Windows"
        if self.demo:
            subtitle = "Demo mode — synthetic hand, mouse stays local"
        ctk.CTkLabel(right, text=subtitle, text_color="#93a0b5").pack(anchor="w", padx=20, pady=(0, 14))

        self.start_button = ctk.CTkButton(
            right,
            text="Start tracking",
            height=44,
            font=ctk.CTkFont(size=16, weight="bold"),
            fg_color="#2f6fed",
            hover_color="#3d7dff",
            command=self._toggle_pause,
        )
        self.start_button.pack(fill="x", padx=20, pady=(0, 8))
        ctk.CTkLabel(
            right,
            text="Hotkey: Ctrl+Shift+Space  or  F8",
            text_color="#8b97ab",
            font=ctk.CTkFont(size=12),
        ).pack(anchor="w", padx=20, pady=(0, 14))

        self.camera_menu = ctk.CTkOptionMenu(
            right,
            values=["Camera 0"],
            command=self._on_camera,
            fg_color="#1d2431",
            button_color="#2a3344",
        )
        self._labeled(right, "Camera")
        self.camera_menu.pack(fill="x", padx=20, pady=(0, 10))

        self.mirror_switch = ctk.CTkSwitch(
            right,
            text="Mirror camera (move right = cursor right)",
            command=self._on_settings_changed,
        )
        self.mirror_switch.pack(anchor="w", padx=20, pady=(4, 12))

        self.margin_slider = self._slider_row(right, "Active zone margin", 0.02, 0.35)
        self.smooth_slider = self._slider_row(right, "Smoothing", 0.0, 1.0)
        self.dead_slider = self._slider_row(right, "Dead zone", 0.0, 1.0)
        self.pinch_slider = self._slider_row(right, "Pinch sensitivity", 0.0, 1.0)

        sheet = ctk.CTkFrame(right, fg_color="#1b2230", corner_radius=12)
        sheet.pack(fill="both", expand=True, padx=20, pady=(8, 18))
        ctk.CTkLabel(
            sheet,
            text="Gesture cheat sheet",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="#e8eef8",
        ).pack(anchor="w", padx=14, pady=(12, 6))
        ctk.CTkLabel(
            sheet,
            text=CHEAT_SHEET,
            justify="left",
            anchor="w",
            text_color="#c3cede",
            font=ctk.CTkFont(size=13),
        ).pack(anchor="w", padx=14, pady=(0, 12))

    def _labeled(self, parent: ctk.CTkFrame, text: str) -> None:
        ctk.CTkLabel(parent, text=text, text_color="#c5d0e0").pack(anchor="w", padx=20)

    def _slider_row(self, parent: ctk.CTkFrame, label: str, low: float, high: float) -> ctk.CTkSlider:
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        wrap.pack(fill="x", padx=20, pady=(2, 6))
        row = ctk.CTkFrame(wrap, fg_color="transparent")
        row.pack(fill="x")
        ctk.CTkLabel(row, text=label, text_color="#c5d0e0").pack(side="left")
        value = ctk.CTkLabel(row, text="", text_color="#8ea0b8")
        value.pack(side="right")
        slider = ctk.CTkSlider(
            wrap,
            from_=low,
            to=high,
            number_of_steps=100,
            command=lambda _v, s=None: self._on_settings_changed(),
        )
        slider.pack(fill="x", pady=(4, 0))
        slider._value_label = value  # type: ignore[attr-defined]
        return slider

    def _refresh_cameras(self) -> None:
        if self.demo:
            values = ["Demo feed"]
            self.camera_menu.configure(values=values)
            self.camera_menu.set(values[0])
            return
        cameras = list_cameras()
        if not cameras:
            cameras = [self.config_data.camera_index]
        values = [f"Camera {index}" for index in cameras]
        self.camera_menu.configure(values=values)
        current = f"Camera {self.config_data.camera_index}"
        self.camera_menu.set(current if current in values else values[0])

    def _sync_controls_from_config(self) -> None:
        cfg = self.config_data
        if cfg.mirror:
            self.mirror_switch.select()
        else:
            self.mirror_switch.deselect()
        self.margin_slider.set(cfg.active_zone_margin)
        self.smooth_slider.set(cfg.smoothing)
        self.dead_slider.set(cfg.dead_zone)
        self.pinch_slider.set(cfg.pinch_sensitivity)
        self._update_slider_labels()
        self._update_pause_button()

    def _update_slider_labels(self) -> None:
        self.margin_slider._value_label.configure(text=f"{self.margin_slider.get():.2f}")  # type: ignore[attr-defined]
        self.smooth_slider._value_label.configure(text=f"{self.smooth_slider.get():.2f}")  # type: ignore[attr-defined]
        self.dead_slider._value_label.configure(text=f"{self.dead_slider.get():.2f}")  # type: ignore[attr-defined]
        self.pinch_slider._value_label.configure(text=f"{self.pinch_slider.get():.2f}")  # type: ignore[attr-defined]

    def _read_controls(self) -> AppConfig:
        camera_index = self.config_data.camera_index
        if not self.demo:
            label = self.camera_menu.get()
            try:
                camera_index = int(label.split()[-1])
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
        ).clamp()

    def _on_camera(self, _value: str) -> None:
        self._on_settings_changed()

    def _on_settings_changed(self) -> None:
        self._update_slider_labels()
        self.config_data = self._read_controls()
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

    def _update_pause_button(self) -> None:
        if self.engine.paused:
            self.start_button.configure(text="Start tracking", fg_color="#2f6fed", hover_color="#3d7dff")
        else:
            self.start_button.configure(text="Pause tracking", fg_color="#c9842a", hover_color="#d9963d")

    def _tick(self) -> None:
        if self._closing:
            return
        preview = self.engine.snapshot()
        self._update_pause_button()
        status = preview.status
        bg, fg = STATUS_COLORS.get(status, ("#2a2e38", "#c5cad6"))
        self.status_badge.configure(text=f"  {status}  ", fg_color=bg, text_color=fg)
        self.fps_label.configure(text=f"{preview.fps:.1f} FPS")
        model = preview.error or preview.model_status
        self.model_label.configure(text=model)
        if preview.frame_bgr is not None:
            self._show_frame(preview.frame_bgr)
        self.after(16, self._tick)

    def _show_frame(self, frame_bgr) -> None:
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        image = Image.fromarray(rgb)
        label_w = max(self.preview_label.winfo_width(), 640)
        label_h = max(self.preview_label.winfo_height(), 420)
        image.thumbnail((label_w, label_h), Image.Resampling.LANCZOS)
        ctk_image = ctk.CTkImage(light_image=image, dark_image=image, size=image.size)
        self._preview_image = ctk_image
        self.preview_label.configure(image=ctk_image, text="")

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
            grab = ImageGrab.grab(bbox=(x, y, x + w, y + h))
            grab.save(path)
        except Exception:
            # Fallback: save the preview frame if a desktop grab is unavailable.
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
    parser.add_argument("--screenshot-delay", type=float, default=2.4, help=argparse.SUPPRESS)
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
