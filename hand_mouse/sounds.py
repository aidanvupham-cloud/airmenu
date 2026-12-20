"""Original crystalline UI chimes synthesized with simple DSP. No sampled audio."""

from __future__ import annotations

import math
import struct
import sys
import time
import wave
from pathlib import Path


SAMPLE_RATE = 44100
EVENTS = ("summon", "dismiss", "select", "hover", "click")


def synthesize(event: str, sample_rate: int = SAMPLE_RATE) -> list[float]:
    """Return mono float samples in -1..1 for one UI event."""
    if event == "summon":
        return _mix(
            sample_rate,
            0.46,
            (
                _glass_note(sample_rate, 0.00, 0.28, 880.00, 0.34),
                _glass_note(sample_rate, 0.11, 0.34, 1318.51, 0.30),
                _glass_note(sample_rate, 0.11, 0.30, 1975.53, 0.10),
            ),
        )
    if event == "dismiss":
        return _mix(
            sample_rate,
            0.40,
            (
                _glass_note(sample_rate, 0.00, 0.24, 1174.66, 0.26),
                _glass_note(sample_rate, 0.10, 0.28, 783.99, 0.24),
            ),
        )
    if event == "select":
        return _mix(
            sample_rate,
            0.18,
            (
                _glass_note(sample_rate, 0.00, 0.16, 1567.98, 0.32),
                _glass_note(sample_rate, 0.02, 0.14, 2093.00, 0.12),
            ),
        )
    if event == "hover":
        return _mix(
            sample_rate,
            0.045,
            (_glass_note(sample_rate, 0.00, 0.04, 2093.00, 0.12, attack=0.002, release=0.03),),
        )
    if event == "click":
        return _mix(
            sample_rate,
            0.08,
            (
                _glass_note(sample_rate, 0.00, 0.07, 987.77, 0.18, attack=0.002, release=0.05),
                _glass_note(sample_rate, 0.00, 0.05, 1975.53, 0.06, attack=0.001, release=0.04),
            ),
        )
    raise ValueError(f"Unknown UI sound: {event}")


def write_wav(path: Path, samples: list[float], sample_rate: int = SAMPLE_RATE) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = bytearray()
    for sample in samples:
        clipped = -1.0 if sample < -1.0 else 1.0 if sample > 1.0 else sample
        frames.extend(struct.pack("<h", int(round(clipped * 32767.0))))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(bytes(frames))
    return path


def synthesize_all(directory: Path, sample_rate: int = SAMPLE_RATE) -> dict[str, Path]:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for event in EVENTS:
        path = directory / f"{event}.wav"
        write_wav(path, synthesize(event, sample_rate), sample_rate)
        paths[event] = path
    return paths


def ensure_sounds(directory: Path) -> dict[str, Path]:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    missing = False
    for event in EVENTS:
        path = directory / f"{event}.wav"
        paths[event] = path
        if not path.is_file() or path.stat().st_size < 64:
            missing = True
    if missing:
        return synthesize_all(directory)
    return paths


class SoundPlayer:
    """Async UI sounds. Playback is a no-op on non-Windows hosts."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        directory: Path | None = None,
        hover_gap_s: float = 0.09,
    ) -> None:
        self.enabled = bool(enabled)
        self.directory = Path(directory) if directory is not None else Path.cwd() / "sounds"
        self.hover_gap_s = float(hover_gap_s)
        self.paths = ensure_sounds(self.directory)
        self.history: list[str] = []
        self._last_hover = 0.0

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = bool(enabled)

    def play(self, event: str) -> bool:
        if not self.enabled:
            return False
        path = self.paths.get(event)
        if path is None or not path.is_file():
            return False
        self.history.append(event)
        if sys.platform == "win32":
            try:
                import winsound

                winsound.PlaySound(
                    str(path),
                    winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
                )
            except Exception:
                return False
        return True

    def play_hover(self) -> bool:
        now = time.perf_counter()
        if now - self._last_hover < self.hover_gap_s:
            return False
        played = self.play("hover")
        if played:
            self._last_hover = now
        return played


def _glass_note(
    sample_rate: int,
    start_s: float,
    duration_s: float,
    freq: float,
    amp: float,
    *,
    attack: float = 0.006,
    release: float = 0.16,
) -> list[float]:
    total = int(round((start_s + duration_s) * sample_rate))
    start = int(round(start_s * sample_rate))
    length = max(int(round(duration_s * sample_rate)), 1)
    out = [0.0] * total
    for i in range(length):
        t = i / sample_rate
        env = _envelope(i, length, attack, release, sample_rate)
        # Soft exponential decay keeps the tail glassy rather than buzzy.
        env *= math.exp(-2.4 * t / max(duration_s, 1e-3))
        sine = math.sin(2.0 * math.pi * freq * t)
        triangle = _triangle(freq * t)
        shimmer = 0.18 * math.sin(2.0 * math.pi * freq * 2.01 * t)
        air = 0.08 * math.sin(2.0 * math.pi * freq * 3.0 * t)
        sample = amp * env * (0.72 * sine + 0.18 * triangle + shimmer + air)
        out[start + i] += sample
    return out


def _envelope(i: int, n: int, attack: float, release: float, sample_rate: int) -> float:
    attack_n = max(int(attack * sample_rate), 1)
    release_n = max(int(release * sample_rate), 1)
    if i < attack_n:
        return i / attack_n
    if i > n - release_n:
        return max(0.0, (n - i) / release_n)
    return 1.0


def _triangle(phase: float) -> float:
    frac = phase - math.floor(phase)
    return 4.0 * abs(frac - 0.5) - 1.0


def _mix(sample_rate: int, duration_s: float, parts: tuple[list[float], ...]) -> list[float]:
    n = max(int(round(duration_s * sample_rate)), 1)
    mixed = [0.0] * n
    for part in parts:
        for i, sample in enumerate(part):
            if i >= n:
                break
            mixed[i] += sample
    peak = max((abs(sample) for sample in mixed), default=1.0)
    if peak > 0.95:
        scale = 0.95 / peak
        mixed = [sample * scale for sample in mixed]
    return mixed
