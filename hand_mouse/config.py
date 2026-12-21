"""Load and save user settings as local JSON."""

from __future__ import annotations

import json
import os
import sys
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from hand_mouse.apps import default_pinned_apps, sanitize_pinned_apps
from hand_mouse.landmarks import ANCHOR_INDEX, ANCHOR_MODES, ANCHOR_PALM
from hand_mouse.macros import default_macros, sanitize_macros
from hand_mouse.monitors import MONITOR_EDGE_JUMP, MONITOR_LOCK, MONITOR_MODES, MONITOR_SPAN


APP_DIR_NAME = "HandMouseController"


@dataclass
class AppConfig:
    camera_index: int = 0
    mirror: bool = True
    active_zone_margin: float = 0.19
    smoothing: float = 0.55
    dead_zone: float = 0.35
    pinch_sensitivity: float = 0.55
    start_paused: bool = True
    anchor_mode: str = ANCHOR_PALM
    pinch_lock: bool = True
    monitor_mode: str = MONITOR_EDGE_JUMP
    locked_monitor: int = 1
    calibration_open: bool = False
    touch_mode: bool = True
    scroll_enabled: bool = True
    sound_enabled: bool = True
    show_camera_on_start: bool = True
    pinned_apps: list = field(default_factory=default_pinned_apps)
    macros: list = field(default_factory=default_macros)

    def clamp(self) -> "AppConfig":
        self.camera_index = max(int(self.camera_index), 0)
        self.mirror = bool(self.mirror)
        self.active_zone_margin = _clamp(self.active_zone_margin, 0.02, 0.35)
        self.smoothing = _clamp(self.smoothing, 0.0, 1.0)
        self.dead_zone = _clamp(self.dead_zone, 0.0, 1.0)
        self.pinch_sensitivity = _clamp(self.pinch_sensitivity, 0.0, 1.0)
        self.start_paused = bool(self.start_paused)
        self.anchor_mode = self.anchor_mode if self.anchor_mode in ANCHOR_MODES else ANCHOR_PALM
        self.pinch_lock = bool(self.pinch_lock)
        self.monitor_mode = self.monitor_mode if self.monitor_mode in MONITOR_MODES else MONITOR_EDGE_JUMP
        self.locked_monitor = max(int(self.locked_monitor), 1)
        self.calibration_open = bool(self.calibration_open)
        self.touch_mode = bool(self.touch_mode)
        self.scroll_enabled = bool(self.scroll_enabled)
        self.sound_enabled = bool(self.sound_enabled)
        self.show_camera_on_start = bool(self.show_camera_on_start)
        self.pinned_apps = sanitize_pinned_apps(self.pinned_apps)
        self.macros = sanitize_macros(self.macros)
        return self

    def dead_zone_pixels(self, screen_width: int) -> float:
        # Slider 0..1 maps to 0..28 px on a 1920-wide screen, scaled gently.
        scale = max(screen_width, 1) / 1920.0
        return self.dead_zone * 28.0 * scale

    def to_dict(self) -> dict[str, Any]:
        return asdict(self.clamp())


def _clamp(value: float, low: float, high: float) -> float:
    value = float(value)
    return low if value < low else high if value > high else value


def default_config() -> AppConfig:
    return AppConfig()


def user_data_dir() -> Path:
    if sys.platform == "win32":
        root = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(root) / APP_DIR_NAME
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "hand-mouse-controller"
    return Path.home() / ".config" / "hand-mouse-controller"


def default_config_path() -> Path:
    return user_data_dir() / "config.json"


def default_model_path() -> Path:
    return user_data_dir() / "models" / "hand_landmarker.task"


def load_config(path: Path | None = None) -> AppConfig:
    config_path = Path(path) if path is not None else default_config_path()
    if not config_path.is_file():
        return default_config()
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default_config()
    if not isinstance(raw, dict):
        return default_config()

    data = default_config().to_dict()
    for key in data:
        if key in raw:
            data[key] = raw[key]
    try:
        return AppConfig(**data).clamp()
    except (TypeError, ValueError):
        return default_config()


def save_config(config: AppConfig, path: Path | None = None) -> Path:
    config_path = Path(path) if path is not None else default_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(config.clamp().to_dict(), indent=2, sort_keys=True)
    tmp_path = config_path.with_suffix(".json.tmp")
    tmp_path.write_text(payload + "\n", encoding="utf-8")
    tmp_path.replace(config_path)
    return config_path


def merge_config(base: AppConfig, **overrides: Any) -> AppConfig:
    data = deepcopy(base.to_dict())
    data.update({k: v for k, v in overrides.items() if v is not None})
    return AppConfig(**data).clamp()


# Re-export mode constants for GUI callers.
ANCHOR_CHOICES = (
    (ANCHOR_PALM, "Palm / Knuckle (anti-drift)"),
    (ANCHOR_INDEX, "Index fingertip"),
)
MONITOR_CHOICES = (
    (MONITOR_EDGE_JUMP, "Edge Jump"),
    (MONITOR_SPAN, "Span All Monitors"),
    (MONITOR_LOCK, "Lock to Display"),
)
_ = (MONITOR_LOCK, MONITOR_SPAN)
