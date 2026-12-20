from pathlib import Path

from hand_mouse.apps import (
    WS_EX_TOOLWINDOW,
    WindowInfo,
    add_pinned_app,
    default_pinned_apps,
    demo_open_windows,
    filter_windows,
    launch_app,
    list_open_windows,
    remove_pinned_app,
    sanitize_pinned_apps,
    should_include_window,
    AppActionLog,
)
from hand_mouse.config import AppConfig, load_config, save_config


def test_window_filter_drops_invisible_tool_empty_and_airmenu():
    windows = [
        WindowInfo(1, "Browser — Docs", True, 0, 0),
        WindowInfo(2, "", True, 0, 0),
        WindowInfo(3, "Hidden", False, 0, 0),
        WindowInfo(4, "Tray helper", True, WS_EX_TOOLWINDOW, 0, True),
        WindowInfo(5, "AirMenu", True, 0, 0),
        WindowInfo(6, "Hand Mouse Controller", True, 0, 0),
        WindowInfo(9, "AirMenu Camera", True, 0, 0),
        WindowInfo(7, "Notepad", True, 0, 0),
        WindowInfo(8, "Owned by us", True, 0, 0),
    ]
    kept = filter_windows(windows, own_hwnds={8})
    titles = [item.title for item in kept]
    assert titles == ["Browser — Docs", "Notepad"]
    assert should_include_window(windows[0])
    assert not should_include_window(windows[3])


def test_demo_open_windows_are_filtered_to_real_apps():
    kept = list_open_windows(demo=True)
    titles = [item.title for item in kept]
    assert "Browser — AirMenu Docs" in titles
    assert "Calculator" in titles
    assert "Terminal — PowerShell" in titles
    assert all(item.visible and item.title for item in kept)
    assert not any("AirMenu" == item.title for item in kept)
    assert len(kept) < len(demo_open_windows())


def test_pinned_app_add_and_remove():
    pinned = default_pinned_apps()
    names = [item["name"] for item in pinned]
    assert names[:5] == ["Browser", "File Explorer", "Calculator", "Notepad", "Terminal"]

    updated = add_pinned_app(pinned, r"C:\Tools\Paint.exe", "Paint")
    assert updated[-1] == {"name": "Paint", "path": r"C:\Tools\Paint.exe"}
    # Adding the same path updates the label instead of duplicating.
    updated = add_pinned_app(updated, r"C:\Tools\Paint.exe", "Paint 3D")
    assert sum(1 for item in updated if item["path"].endswith("Paint.exe")) == 1
    assert updated[-1]["name"] == "Paint 3D"

    trimmed = remove_pinned_app(updated, r"C:\Tools\Paint.exe")
    assert all(item["name"] != "Paint 3D" for item in trimmed)
    assert [item["name"] for item in trimmed] == names


def test_pinned_apps_round_trip_in_config(tmp_path: Path):
    path = tmp_path / "config.json"
    cfg = AppConfig()
    cfg.pinned_apps = add_pinned_app(cfg.pinned_apps, "/opt/demo/notes.bat", "Notes")
    cfg.pinned_apps = remove_pinned_app(cfg.pinned_apps, cfg.pinned_apps[0]["path"])
    save_config(cfg, path)
    loaded = load_config(path)
    names = [item["name"] for item in loaded.pinned_apps]
    assert "Notes" in names
    assert "Browser" not in names
    assert loaded.pinned_apps[-1]["path"] == "/opt/demo/notes.bat"


def test_invalid_pinned_apps_fall_back_or_sanitize():
    assert sanitize_pinned_apps("nope") == default_pinned_apps()
    cleaned = sanitize_pinned_apps(
        [
            {"name": "Ok", "path": "ok.exe"},
            {"name": "", "path": "missing-name.exe"},
            {"name": "Dup", "path": "ok.exe"},
            "skip-me",
        ]
    )
    assert cleaned == [{"name": "Ok", "path": "ok.exe"}]


def test_demo_launch_and_focus_are_logged():
    log = AppActionLog()
    assert launch_app("notepad", demo=True, log=log)
    from hand_mouse.apps import focus_window

    assert focus_window(104, demo=True, log=log)
    assert log.history == [("launch", "notepad"), ("focus", 104)]
