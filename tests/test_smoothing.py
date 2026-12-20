from math import hypot

from hand_mouse.smoothing import CursorSmoother, OneEuroFilter, smoothing_params


def test_one_euro_passes_first_sample_and_follows_trend():
    filt = OneEuroFilter(min_cutoff=1.2, beta=0.4)
    assert filt.filter(10.0, 0.0) == 10.0
    value = 10.0
    for i in range(1, 12):
        value = filt.filter(10.0 + i, i / 30.0)
    assert value > 16.0
    assert value <= 21.0


def test_one_euro_reduces_jitter_relative_to_raw_signal():
    filt = OneEuroFilter(min_cutoff=0.7, beta=0.05)
    raw = []
    smooth = []
    for i in range(40):
        sample = 100.0 + (4.0 if i % 2 == 0 else -4.0)
        raw.append(sample)
        smooth.append(filt.filter(sample, i / 30.0))
    raw_travel = sum(abs(raw[i] - raw[i - 1]) for i in range(1, len(raw)))
    smooth_travel = sum(abs(smooth[i] - smooth[i - 1]) for i in range(1, len(smooth)))
    assert smooth_travel < raw_travel * 0.55


def test_dead_zone_holds_cursor_when_hovering():
    smoother = CursorSmoother(smoothing=0.0, dead_zone_px=8.0)
    x0, y0 = smoother.update(400.0, 300.0, 0.0)
    held = []
    for i in range(1, 10):
        # Tiny jitter well inside the dead zone after the first lock.
        held.append(smoother.update(400.0 + (1.5 if i % 2 == 0 else -1.2), 300.4, i / 30.0))
    assert all(hypot(x - x0, y - y0) < 1e-6 for x, y in held)


def test_dead_zone_releases_when_the_hand_moves():
    smoother = CursorSmoother(smoothing=0.0, dead_zone_px=6.0)
    smoother.update(200.0, 200.0, 0.0)
    x, y = smoother.update(240.0, 200.0, 1.0 / 30.0)
    assert x > 220.0
    assert abs(y - 200.0) < 8.0


def test_higher_smoothing_lowers_cutoff():
    low_cut, low_beta = smoothing_params(0.0)
    high_cut, high_beta = smoothing_params(1.0)
    assert high_cut < low_cut
    assert high_beta < low_beta
