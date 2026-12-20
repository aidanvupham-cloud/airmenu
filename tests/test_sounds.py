import wave
from pathlib import Path

from hand_mouse.config import AppConfig, load_config, save_config
from hand_mouse.sounds import EVENTS, SoundPlayer, synthesize, synthesize_all


def test_synthesizer_writes_valid_wav_for_every_ui_event(tmp_path: Path):
    paths = synthesize_all(tmp_path)
    assert set(paths) == set(EVENTS)
    for event in EVENTS:
        samples = synthesize(event)
        assert len(samples) > 100
        assert max(abs(sample) for sample in samples) > 0.01
        path = paths[event]
        assert path.is_file()
        assert path.stat().st_size > 64
        with wave.open(str(path), "rb") as handle:
            assert handle.getnchannels() == 1
            assert handle.getsampwidth() == 2
            assert handle.getframerate() == 44100
            assert handle.getnframes() > 100


def test_sound_player_respects_enabled_toggle(tmp_path: Path):
    player = SoundPlayer(enabled=False, directory=tmp_path)
    assert player.play("summon") is False
    assert player.history == []
    player.set_enabled(True)
    assert player.play("summon") is True
    assert player.play("dismiss") is True
    assert player.play("select") is True
    assert player.play("click") is True
    assert player.play_hover() is True
    assert player.history == ["summon", "dismiss", "select", "click", "hover"]
    player.set_enabled(False)
    assert player.play("select") is False
    assert player.history[-1] == "hover"


def test_hover_ticks_are_throttled(tmp_path: Path):
    player = SoundPlayer(enabled=True, directory=tmp_path, hover_gap_s=10.0)
    assert player.play_hover() is True
    assert player.play_hover() is False
    assert player.history == ["hover"]


def test_sound_effects_toggle_round_trips_in_config(tmp_path: Path):
    path = tmp_path / "config.json"
    cfg = AppConfig(sound_enabled=False)
    save_config(cfg, path)
    loaded = load_config(path)
    assert loaded.sound_enabled is False
    loaded.sound_enabled = True
    save_config(loaded, path)
    assert load_config(path).sound_enabled is True
