import zipfile
from pathlib import Path

from hand_mouse.updater import (
    apply_update,
    check_for_updates,
    file_sha256,
    is_preserved,
    needs_update,
    read_local_version,
    requirements_changed,
    versions_match,
    write_local_version,
)


def _write_zip(path: Path, files: dict[str, str | bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            data = content if isinstance(content, bytes) else content.encode("utf-8")
            archive.writestr(f"airmenu-main/{name}", data)
    return path


def test_version_comparison_and_force_flag():
    assert versions_match("abc123", "ABC123")
    assert not versions_match(None, "abc123")
    assert not versions_match("abc123", "def456")
    assert needs_update("abc123", "def456")
    assert not needs_update("abc123", "abc123")
    assert needs_update("abc123", "abc123", force=True)
    assert needs_update(None, "abc123")


def test_check_for_updates_reports_up_to_date_or_available(tmp_path: Path):
    write_local_version(tmp_path, "aaa111")
    current = check_for_updates(tmp_path, fetch_sha=lambda _repo, _branch: "aaa111")
    assert current.status == "up_to_date"
    assert current.message == "Up to date"

    newer = check_for_updates(tmp_path, fetch_sha=lambda _repo, _branch: "bbb222")
    assert newer.status == "update_available"
    assert newer.remote_sha == "bbb222"


def test_update_preserves_venv_and_model_while_overwriting_app_files(tmp_path: Path):
    install = tmp_path / "install"
    install.mkdir()
    (install / "hand_mouse").mkdir()
    (install / "hand_mouse" / "gui.py").write_text("OLD GUI\n", encoding="utf-8")
    (install / "requirements.txt").write_text("mediapipe\n", encoding="utf-8")
    (install / ".venv" / "Scripts").mkdir(parents=True)
    (install / ".venv" / "Scripts" / "python.exe").write_text("keep-venv", encoding="utf-8")
    (install / "models").mkdir()
    (install / "models" / "hand_landmarker.task").write_bytes(b"keep-model")
    (install / "hand_landmarker.task").write_bytes(b"keep-root-model")
    (install / "config.json").write_text('{"mirror": true}\n', encoding="utf-8")
    write_local_version(install, "oldsha")

    archive = _write_zip(
        tmp_path / "main.zip",
        {
            "hand_mouse/gui.py": "NEW GUI\n",
            "requirements.txt": "mediapipe\n",
            "README.md": "updated readme\n",
            ".venv/Scripts/python.exe": "evil-venv",
            "models/hand_landmarker.task": b"evil-model",
            "hand_landmarker.task": b"evil-root-model",
            "config.json": '{"mirror": false}\n',
        },
    )

    pip_calls: list[Path] = []
    result = apply_update(
        install,
        fetch_sha=lambda _repo, _branch: "newsha",
        download_zip=lambda _repo, _branch, dest: Path(dest).write_bytes(archive.read_bytes()) or Path(dest),
        pip_install=lambda root: pip_calls.append(root),
    )

    assert result.status == "updated"
    assert result.message == "Updated — restart to apply"
    assert (install / "hand_mouse" / "gui.py").read_text(encoding="utf-8") == "NEW GUI\n"
    assert (install / "README.md").read_text(encoding="utf-8") == "updated readme\n"
    assert (install / ".venv" / "Scripts" / "python.exe").read_text(encoding="utf-8") == "keep-venv"
    assert (install / "models" / "hand_landmarker.task").read_bytes() == b"keep-model"
    assert (install / "hand_landmarker.task").read_bytes() == b"keep-root-model"
    assert (install / "config.json").read_text(encoding="utf-8") == '{"mirror": true}\n'
    assert read_local_version(install) == "newsha"
    assert pip_calls == []
    assert result.requirements_changed is False


def test_requirements_hash_change_triggers_pip_only_when_needed(tmp_path: Path):
    install = tmp_path / "install"
    install.mkdir()
    (install / "requirements.txt").write_text("mediapipe\n", encoding="utf-8")
    (install / "app.py").write_text("old\n", encoding="utf-8")
    write_local_version(install, "sha-1")

    unchanged = _write_zip(
        tmp_path / "same.zip",
        {"requirements.txt": "mediapipe\n", "app.py": "new\n"},
    )
    pip_calls: list[str] = []
    same = apply_update(
        install,
        fetch_sha=lambda _repo, _branch: "sha-2",
        download_zip=lambda _r, _b, dest: Path(dest).write_bytes(unchanged.read_bytes()) or Path(dest),
        pip_install=lambda _root: pip_calls.append("pip"),
    )
    assert same.requirements_changed is False
    assert pip_calls == []
    assert (install / "app.py").read_text(encoding="utf-8") == "new\n"

    changed_zip = _write_zip(
        tmp_path / "changed.zip",
        {"requirements.txt": "mediapipe\nopencv\n", "app.py": "newer\n"},
    )
    before = file_sha256(install / "requirements.txt")
    changed = apply_update(
        install,
        force=True,
        fetch_sha=lambda _repo, _branch: "sha-3",
        download_zip=lambda _r, _b, dest: Path(dest).write_bytes(changed_zip.read_bytes()) or Path(dest),
        pip_install=lambda _root: pip_calls.append("pip"),
    )
    after = file_sha256(install / "requirements.txt")
    assert requirements_changed(before, after)
    assert changed.requirements_changed is True
    assert pip_calls == ["pip"]
    assert read_local_version(install) == "sha-3"


def test_preserved_paths_include_venv_git_and_models():
    assert is_preserved(Path(".venv/Scripts/python.exe"))
    assert is_preserved(Path(".git/HEAD"))
    assert is_preserved(Path("models/hand_landmarker.task"))
    assert is_preserved(Path("config.json"))
    assert not is_preserved(Path("hand_mouse/gui.py"))
    assert not is_preserved(Path("requirements.txt"))
