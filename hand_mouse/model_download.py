"""Download the official MediaPipe hand landmarker model on first run."""

from __future__ import annotations

import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from hand_mouse.config import default_model_path

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task"
)
MIN_MODEL_BYTES = 1_000_000

ProgressCallback = Callable[[str, float], None]


def model_is_ready(path: Path | None = None) -> bool:
    model_path = Path(path) if path is not None else default_model_path()
    try:
        return model_path.is_file() and model_path.stat().st_size >= MIN_MODEL_BYTES
    except OSError:
        return False


def ensure_model(
    path: Path | None = None,
    progress: ProgressCallback | None = None,
    timeout: float = 60.0,
) -> Path:
    model_path = Path(path) if path is not None else default_model_path()
    if model_is_ready(model_path):
        if progress:
            progress("Hand tracking model ready", 1.0)
        return model_path

    model_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = model_path.with_suffix(".task.part")
    if progress:
        progress("Downloading hand tracking model…", 0.0)

    try:
        request = urllib.request.Request(
            MODEL_URL,
            headers={"User-Agent": "HandMouseController/1.0"},
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            total = int(response.headers.get("Content-Length") or 0)
            downloaded = 0
            with tmp_path.open("wb") as handle:
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    handle.write(chunk)
                    downloaded += len(chunk)
                    if progress:
                        fraction = downloaded / total if total else 0.0
                        progress(
                            f"Downloading hand tracking model… {int(fraction * 100)}%",
                            min(fraction, 0.99),
                        )
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise RuntimeError(
            "Could not download hand_landmarker.task. Check your internet "
            f"connection and try again. ({exc})"
        ) from exc

    if not tmp_path.is_file() or tmp_path.stat().st_size < MIN_MODEL_BYTES:
        tmp_path.unlink(missing_ok=True)
        raise RuntimeError("Downloaded hand tracking model looks incomplete.")

    tmp_path.replace(model_path)
    if progress:
        progress("Hand tracking model ready", 1.0)
    return model_path
