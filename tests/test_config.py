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
    )
    save_config(original, path)
    loaded = load_config(path)
    assert loaded.camera_index == 2
    assert loaded.mirror is False
    assert abs(loaded.active_zone_margin - 0.22) < 1e-9
    assert abs(loaded.smoothing - 0.71) < 1e-9
    assert abs(loaded.dead_zone - 0.18) < 1e-9
    assert abs(loaded.pinch_sensitivity - 0.83) < 1e-9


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
