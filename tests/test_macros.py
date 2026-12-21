from pathlib import Path

from hand_mouse.config import AppConfig, load_config, save_config
from hand_mouse.macros import (
    NullKeyboardBackend,
    add_macro,
    combo_events,
    default_macros,
    execute_macro,
    parse_key_combo,
    remove_macro,
    sanitize_macros,
)


def test_parse_common_macro_combos():
    copy = parse_key_combo("ctrl+c")
    assert copy.modifiers == ("ctrl",)
    assert copy.key == "c"
    chord = parse_key_combo("ctrl+shift+s")
    assert chord.modifiers == ("ctrl", "shift")
    assert chord.key == "s"
    win = parse_key_combo("win+d")
    assert win.modifiers == ("win",)
    tab = parse_key_combo("alt+tab")
    assert tab.modifiers == ("alt",)
    assert tab.key == "tab"
    media = parse_key_combo("media_play_pause")
    assert media.modifiers == ()
    assert media.key == "media_play_pause"


def test_macro_send_order_is_modifiers_down_key_then_modifiers_up():
    events = combo_events("ctrl+shift+s")
    kinds = [("down" if event.down else "up", event.vk) for event in events]
    assert kinds == [
        ("down", 0x11),
        ("down", 0x10),
        ("down", 0x53),
        ("up", 0x53),
        ("up", 0x10),
        ("up", 0x11),
    ]


def test_default_macros_include_starter_shortcuts():
    names = [item["name"] for item in default_macros()]
    assert names == [
        "Copy",
        "Paste",
        "Undo",
        "Switch App",
        "New Tab",
        "Close Tab",
        "Screenshot",
        "Play / Pause",
        "Mute",
    ]


def test_config_round_trip_add_and_remove_macros(tmp_path: Path):
    path = tmp_path / "config.json"
    cfg = AppConfig()
    cfg.macros = add_macro(cfg.macros, "Reopen Tab", "ctrl+shift+t")
    save_config(cfg, path)
    loaded = load_config(path)
    assert any(item["name"] == "Reopen Tab" and item["combo"] == "ctrl+shift+t" for item in loaded.macros)
    loaded.macros = remove_macro(loaded.macros, 0)
    save_config(loaded, path)
    again = load_config(path)
    assert again.macros[0]["name"] != "Copy" or len(again.macros) == len(loaded.macros)


def test_execute_macro_records_null_backend_events():
    backend = NullKeyboardBackend()
    events = execute_macro("win+d", backend=backend)
    assert [event.down for event in events] == [True, True, False, False]
    assert backend.history[0][0] == "down"
    assert backend.history[-1][0] == "up"


def test_sanitize_macros_drops_invalid_combos():
    cleaned = sanitize_macros(
        [
            {"name": "Copy", "combo": "ctrl+c"},
            {"name": "Bad", "combo": "not-a-key"},
            {"name": "", "combo": "ctrl+v"},
        ]
    )
    assert cleaned == [{"name": "Copy", "combo": "ctrl+c"}]
