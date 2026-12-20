"""One-click GitHub updater that works even when Git is not installed."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


DEFAULT_REPO = "aidanvupham-cloud/airmenu"
DEFAULT_BRANCH = "main"
VERSION_FILE = ".airmenu_version"
USER_AGENT = "AirMenu-Updater"

PRESERVE_DIR_NAMES = {".venv", "venv", ".git", "__pycache__", ".pytest_cache"}
PRESERVE_FILE_NAMES = {"config.json", "hand_landmarker.task", VERSION_FILE}

FetchSha = Callable[[str, str], str]
DownloadZip = Callable[[str, str, Path], Path]
PipInstall = Callable[[Path], None]


@dataclass
class UpdateResult:
    status: str
    message: str
    local_sha: str | None = None
    remote_sha: str | None = None
    requirements_changed: bool = False
    pip_ran: bool = False
    updated: bool = False


def project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def version_path(root: Path) -> Path:
    return Path(root) / VERSION_FILE


def read_local_version(root: Path) -> str | None:
    path = version_path(root)
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8").strip()
    return text or None


def write_local_version(root: Path, sha: str) -> Path:
    path = version_path(root)
    path.write_text(sha.strip() + "\n", encoding="utf-8")
    return path


def commits_url(repo: str = DEFAULT_REPO, branch: str = DEFAULT_BRANCH) -> str:
    return f"https://api.github.com/repos/{repo}/commits/{branch}"


def archive_url(repo: str = DEFAULT_REPO, branch: str = DEFAULT_BRANCH) -> str:
    return f"https://github.com/{repo}/archive/refs/heads/{branch}.zip"


def versions_match(local_sha: str | None, remote_sha: str | None) -> bool:
    if not local_sha or not remote_sha:
        return False
    return local_sha.strip().lower() == remote_sha.strip().lower()


def needs_update(local_sha: str | None, remote_sha: str, *, force: bool = False) -> bool:
    if force:
        return True
    return not versions_match(local_sha, remote_sha)


def file_sha256(path: Path) -> str | None:
    path = Path(path)
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 64), b""):
            digest.update(chunk)
    return digest.hexdigest()


def requirements_changed(before: str | None, after: str | None) -> bool:
    return before != after


def is_preserved(relative: Path) -> bool:
    parts = Path(relative).parts
    if any(part in PRESERVE_DIR_NAMES for part in parts):
        return True
    name = Path(relative).name
    if name in PRESERVE_FILE_NAMES:
        return True
    lowered = name.lower()
    return lowered.endswith(".task") or lowered.endswith(".part")


def fetch_latest_sha(repo: str = DEFAULT_REPO, branch: str = DEFAULT_BRANCH) -> str:
    request = urllib.request.Request(
        commits_url(repo, branch),
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))
    sha = str(payload.get("sha") or "").strip()
    if not sha:
        raise RuntimeError("GitHub did not return a commit SHA")
    return sha


def download_archive(repo: str, branch: str, destination: Path) -> Path:
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(
        archive_url(repo, branch),
        headers={"User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(request, timeout=120) as response, destination.open("wb") as handle:
        shutil.copyfileobj(response, handle)
    return destination


def _safe_members(archive: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    members = []
    for info in archive.infolist():
        name = info.filename.replace("\\", "/")
        if name.startswith("/") or name.startswith("../") or "/../" in name:
            raise RuntimeError(f"Refusing unsafe zip path: {info.filename}")
        members.append(info)
    return members


def extract_archive(zip_path: Path, destination: Path) -> Path:
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as archive:
        members = _safe_members(archive)
        archive.extractall(destination, members=members)
    children = [path for path in destination.iterdir() if path.name not in {".", ".."}]
    if len(children) == 1 and children[0].is_dir():
        return children[0]
    return destination


def copy_updated_files(source_root: Path, install_dir: Path) -> list[str]:
    source_root = Path(source_root)
    install_dir = Path(install_dir)
    copied: list[str] = []
    for path in source_root.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(source_root)
        if is_preserved(relative):
            continue
        target = install_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        copied.append(relative.as_posix())
    return copied


def venv_pip(install_dir: Path) -> Path | None:
    install_dir = Path(install_dir)
    windows = install_dir / ".venv" / "Scripts" / "pip.exe"
    unix = install_dir / ".venv" / "bin" / "pip"
    if windows.is_file():
        return windows
    if unix.is_file():
        return unix
    return None


def install_requirements(install_dir: Path) -> None:
    pip = venv_pip(install_dir)
    requirements = Path(install_dir) / "requirements.txt"
    if pip is None or not requirements.is_file():
        return
    subprocess.check_call([str(pip), "install", "-r", str(requirements)], cwd=str(install_dir))


def check_for_updates(
    install_dir: Path | None = None,
    *,
    repo: str = DEFAULT_REPO,
    branch: str = DEFAULT_BRANCH,
    force: bool = False,
    fetch_sha: FetchSha | None = None,
) -> UpdateResult:
    root = Path(install_dir) if install_dir is not None else project_root()
    local = read_local_version(root)
    remote = (fetch_sha or fetch_latest_sha)(repo, branch)
    if not needs_update(local, remote, force=force):
        return UpdateResult(
            status="up_to_date",
            message="Up to date",
            local_sha=local,
            remote_sha=remote,
        )
    return UpdateResult(
        status="update_available",
        message="Update available",
        local_sha=local,
        remote_sha=remote,
    )


def apply_update(
    install_dir: Path | None = None,
    *,
    repo: str = DEFAULT_REPO,
    branch: str = DEFAULT_BRANCH,
    force: bool = False,
    fetch_sha: FetchSha | None = None,
    download_zip: DownloadZip | None = None,
    pip_install: PipInstall | None = None,
) -> UpdateResult:
    root = Path(install_dir) if install_dir is not None else project_root()
    check = check_for_updates(root, repo=repo, branch=branch, force=force, fetch_sha=fetch_sha)
    if check.status == "up_to_date":
        return check

    requirements_before = file_sha256(root / "requirements.txt")
    with tempfile.TemporaryDirectory(prefix="airmenu-update-") as tmp:
        tmp_dir = Path(tmp)
        zip_path = tmp_dir / "main.zip"
        (download_zip or download_archive)(repo, branch, zip_path)
        extracted = extract_archive(zip_path, tmp_dir / "extracted")
        copy_updated_files(extracted, root)

    requirements_after = file_sha256(root / "requirements.txt")
    changed = requirements_changed(requirements_before, requirements_after)
    pip_ran = False
    if changed:
        (pip_install or install_requirements)(root)
        pip_ran = venv_pip(root) is not None or pip_install is not None

    remote = check.remote_sha or ""
    write_local_version(root, remote)
    return UpdateResult(
        status="updated",
        message="Updated — restart to apply",
        local_sha=remote,
        remote_sha=remote,
        requirements_changed=changed,
        pip_ran=pip_ran,
        updated=True,
    )


def run_update(
    install_dir: Path | None = None,
    *,
    repo: str = DEFAULT_REPO,
    branch: str = DEFAULT_BRANCH,
    force: bool = False,
    check_only: bool = False,
    fetch_sha: FetchSha | None = None,
    download_zip: DownloadZip | None = None,
    pip_install: PipInstall | None = None,
) -> UpdateResult:
    try:
        if check_only:
            return check_for_updates(
                install_dir, repo=repo, branch=branch, force=force, fetch_sha=fetch_sha
            )
        return apply_update(
            install_dir,
            repo=repo,
            branch=branch,
            force=force,
            fetch_sha=fetch_sha,
            download_zip=download_zip,
            pip_install=pip_install,
        )
    except (urllib.error.URLError, TimeoutError, OSError, RuntimeError, zipfile.BadZipFile, json.JSONDecodeError) as exc:
        return UpdateResult(status="error", message=str(exc))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Update AirMenu from GitHub without Git.")
    parser.add_argument("--repo", default=DEFAULT_REPO)
    parser.add_argument("--branch", default=DEFAULT_BRANCH)
    parser.add_argument("--force", action="store_true", help="Reinstall even if the local SHA matches.")
    parser.add_argument("--check", action="store_true", help="Only check whether an update is available.")
    parser.add_argument("--root", type=Path, default=None, help="Install directory. Defaults to the project root.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = args.root if args.root is not None else project_root()
    print(f"AirMenu updater  ·  {args.repo}@{args.branch}")
    print(f"Install folder: {root}")
    local = read_local_version(root)
    print(f"Local version: {local or 'unknown'}")
    result = run_update(
        root,
        repo=args.repo,
        branch=args.branch,
        force=args.force,
        check_only=args.check,
    )
    if result.remote_sha:
        print(f"Latest commit: {result.remote_sha}")
    print(result.message)
    if result.requirements_changed:
        print("requirements.txt changed; packages were refreshed." if result.pip_ran else "requirements.txt changed.")
    elif result.updated:
        print("requirements.txt unchanged; skipped package install.")
    return 0 if result.status != "error" else 1


if __name__ == "__main__":
    raise SystemExit(main())
