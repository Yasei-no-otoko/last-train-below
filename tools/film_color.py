"""Scene-linear capture to display-referred PQ masters and a matching SDR trim."""

import math

import numpy as np
from numba import njit, prange
from film_denoise import KERNELS, reconstruct

WHITE = 203.0
PEAK = 1000.0
M1, M2 = 2610 / 16384, 2523 / 32
C1, C2, C3 = 3424 / 4096, 2413 / 128, 2392 / 128
# Interpret the exact binary16 bit patterns. Numba need not support float16.
with np.errstate(invalid="ignore"):
    HALF = np.arange(65536, dtype=np.uint16).view(np.float16).astype(np.float32)
_p = (np.arange(4096, dtype=np.float64) / 4095) ** (1 / M2)
PQ_NITS = 10000 * (np.maximum(_p - C1, 0) / (C2 - C3 * _p)) ** (1 / M1)


@njit(inline="always")
def shoulder(x, knee, limit):
    """Return a single gain to preserve the hue of narrowband highlights."""
    if x <= knee:
        return 1.0
    span = limit - knee
    return (knee - span * math.expm1((knee - x) / span)) / x


@njit(inline="always")
def pq12(nits):
    p = (nits / 10000.0) ** M1
    return int(4095 * ((C1 + C2 * p) / (1 + C3 * p)) ** M2 + 0.5)


@njit(parallel=True)
def _grade(raw, dst, rows):
    # D65 matrices are obtained from the published 709 and 2020 xy primaries.
    for y in prange(raw.shape[0]):
        peak, total, luminance = 0.0, 0.0, 0.0
        invalid, negative, highlights = 0, 0, 0
        for x in range(raw.shape[1]):
            r = raw[y, x, 0]
            g = raw[y, x, 1]
            b = raw[y, x, 2]
            if not (math.isfinite(r) and math.isfinite(g) and math.isfinite(b)):
                invalid += 1
                continue
            if min(r, g, b) < 0:
                negative += 1
            r, g, b = max(0.0, r), max(0.0, g), max(0.0, b)
            scale = WHITE * shoulder(max(r, g, b), 1.0, PEAK / WHITE)
            rr = scale * (0.627403895935 * r + 0.329283038378 * g + 0.043313065687 * b)
            gg = scale * (0.069097289358 * r + 0.919540395076 * g + 0.011362315566 * b)
            bb = scale * (0.016391438875 * r + 0.088013307877 * g + 0.895595253248 * b)
            level = max(rr, gg, bb)
            peak = max(peak, level)
            total += level
            luminance += 0.2627 * rr + 0.6780 * gg + 0.0593 * bb
            if level > WHITE + 1e-6:
                highlights += 1
            # gbrp12le is three contiguous full-resolution planes.
            dst[0, y, x] = pq12(gg)
            dst[1, y, x] = pq12(bb)
            dst[2, y, x] = pq12(rr)
        rows[y, 0], rows[y, 1], rows[y, 2] = peak, total, luminance
        rows[y, 3], rows[y, 4], rows[y, 5] = invalid, negative, highlights


def grade(raw, dst):
    """Grade one packed RGBA half frame, returning pre-quantization light levels."""
    _, height, width = dst.shape
    rgba = np.frombuffer(raw, dtype="<u2").reshape(height, width, 4)
    rows = np.empty((height, 6), dtype=np.float64)
    _grade(reconstruct(rgba, HALF, *KERNELS), dst, rows)
    _, total, luminance, invalid, negative, highlights = rows.sum(axis=0)
    if invalid:
        raise ValueError(f"{int(invalid)} pixels contain non-finite RGB")
    return dict(maxRGB=float(rows[:, 0].max()), meanMaxRGB=total / (width * height),
                meanY=luminance / (width * height), negativePixels=int(negative),
                aboveWhitePixels=int(highlights))


@njit(inline="always")
def _sdr16(value):
    # Display-referred SDR, ideal black with a BT.1886 reference display.
    return int(min(1.0, max(value, 0.0)) ** (1 / 2.4) * 65535 + 0.5)


@njit(inline="always")
def _box(src, c, y, x):
    return (PQ_NITS[src[c, y, x]] + PQ_NITS[src[c, y + 1, x]]
            + PQ_NITS[src[c, y, x + 1]] + PQ_NITS[src[c, y + 1, x + 1]]) / (4 * WHITE)


@njit(parallel=True)
def trim_sdr(src, dst):
    """PQ 12-bit GBR to half-size 16-bit SDR GBR with linear-light integration."""
    for y in prange(dst.shape[1]):
        for x in range(dst.shape[2]):
            r = _box(src, 2, y * 2, x * 2)
            g = _box(src, 0, y * 2, x * 2)
            b = _box(src, 1, y * 2, x * 2)
            rr = 1.660491002108 * r - 0.587641138789 * g - 0.072849863320 * b
            gg = -0.124550474522 * r + 1.132899897126 * g - 0.008349422604 * b
            bb = -0.018150763355 * r - 0.100578898008 * g + 1.118729661363 * b
            scale = shoulder(max(rr, gg, bb), 0.4, 1.0)
            dst[0, y, x] = _sdr16(gg * scale)
            dst[1, y, x] = _sdr16(bb * scale)
            dst[2, y, x] = _sdr16(rr * scale)
