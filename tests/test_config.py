from pathlib import Path

from hand_mouse.config import AppConfig, load_config, save_config


def test_missing_config_returns_defaults(tmp_path: Path):
    cfg = load_config(tmp_path / "missing.json")
    assert cfg.mirror is True
    assert cfg.camera_index == 0
    assert 0.0 < cfg.active_zone_margin < 0.4


def test_round_trip_save_and_load(tmp_path: Path):
    path = tmp_path / "nested" / "config.json"
    original = AppConfig(
        camera_index=2,
        mirror=False,
        active_zone_margin=0.22,
        smoothing=0.71,
        dead_zone=0.18,
        pinch_sensitivity=0.83,
        start_paused=True,
        anchor_mode="index",
        pinch_lock=False,
        monitor_mode="span",
        locked_monitor=2,
        calibration_open=True,
        show_camera_on_start=False,
    )
    save_config(original, path)
    loaded = load_config(path)
    assert loaded.camera_index == 2
    assert loaded.mirror is False
    assert abs(loaded.active_zone_margin - 0.22) < 1e-9
    assert abs(loaded.smoothing - 0.71) < 1e-9
    assert abs(loaded.dead_zone - 0.18) < 1e-9
    assert abs(loaded.pinch_sensitivity - 0.83) < 1e-9
    assert loaded.anchor_mode == "index"
    assert loaded.pinch_lock is False
    assert loaded.monitor_mode == "span"
    assert loaded.locked_monitor == 2
    assert loaded.calibration_open is True
    assert loaded.show_camera_on_start is False


def test_corrupt_config_falls_back_to_defaults(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text("{not-json", encoding="utf-8")
    cfg = load_config(path)
    assert cfg == AppConfig()


def test_out_of_range_values_are_clamped(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text(
        '{"camera_index": -4, "mirror": true, "active_zone_margin": 0.9, '
        '"smoothing": 4, "dead_zone": -1, "pinch_sensitivity": 2, "start_paused": true}',
        encoding="utf-8",
    )
    cfg = load_config(path)
    assert cfg.camera_index == 0
    assert cfg.active_zone_margin == 0.35
    assert cfg.smoothing == 1.0
    assert cfg.dead_zone == 0.0
    assert cfg.pinch_sensitivity == 1.0


def test_dead_zone_pixels_scale_with_slider():
    cfg = AppConfig(dead_zone=0.5)
    assert cfg.dead_zone_pixels(1920) == 14.0


def test_new_settings_default_to_anti_drift_and_edge_jump():
    cfg = AppConfig()
    assert cfg.anchor_mode == "palm"
    assert cfg.pinch_lock is True
    assert cfg.monitor_mode == "edge_jump"
    assert cfg.show_camera_on_start is True
    assert 0.18 <= cfg.active_zone_margin <= 0.20
    assert cfg.macros[0]["name"] == "Copy"


def test_invalid_anchor_and_monitor_modes_are_clamped(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text(
        '{"anchor_mode": "wrist", "monitor_mode": "teleport", "locked_monitor": 0, "pinch_lock": true}',
        encoding="utf-8",
    )
    cfg = load_config(path)
    assert cfg.anchor_mode == "palm"
    assert cfg.monitor_mode == "edge_jump"
    assert cfg.locked_monitor == 1
