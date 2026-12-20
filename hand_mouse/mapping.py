"""Map camera-normalized hand coordinates onto the desktop."""

from __future__ import annotations


def clamp(value: float, low: float, high: float) -> float:
    return low if value < low else high if value > high else value


def map_normalized(
    nx: float,
    ny: float,
    *,
    margin: float,
    mirror: bool,
) -> tuple[float, float]:
    """Map a camera point into 0..1 desktop space.

    ``margin`` is the padding on each side of the camera frame. The inner
    active box is stretched to the full screen so a comfortable hand motion
    can reach every edge and corner.
    """
    if mirror:
        nx = 1.0 - nx

    margin = clamp(float(margin), 0.0, 0.45)
    inner = 1.0 - 2.0 * margin
    if inner <= 1e-6:
        inner = 1e-6

    x = (nx - margin) / inner
    y = (ny - margin) / inner
    return clamp(x, 0.0, 1.0), clamp(y, 0.0, 1.0)


def map_to_screen(
    nx: float,
    ny: float,
    *,
    margin: float,
    mirror: bool,
    screen_width: int,
    screen_height: int,
) -> tuple[int, int]:
    """Map a camera point to integer desktop pixels, clamped to the screen."""
    x, y = map_normalized(nx, ny, margin=margin, mirror=mirror)
    width = max(int(screen_width), 1)
    height = max(int(screen_height), 1)
    px = int(round(x * (width - 1)))
    py = int(round(y * (height - 1)))
    px = int(clamp(px, 0, width - 1))
    py = int(clamp(py, 0, height - 1))
    return px, py


def active_zone_rect(
    frame_width: int,
    frame_height: int,
    margin: float,
) -> tuple[int, int, int, int]:
    """Pixel rectangle of the active tracking box inside a camera frame."""
    margin = clamp(float(margin), 0.0, 0.45)
    x1 = int(round(frame_width * margin))
    y1 = int(round(frame_height * margin))
    x2 = int(round(frame_width * (1.0 - margin)))
    y2 = int(round(frame_height * (1.0 - margin)))
    x2 = max(x2, x1 + 1)
    y2 = max(y2, y1 + 1)
    return x1, y1, x2, y2
