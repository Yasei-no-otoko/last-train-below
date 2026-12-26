"""Small, light-conserving spatial reconstruction for finite-aperture renders."""

import numpy as np
from numba import njit, prange

RADIUS = 5
MAX_SIGMA = 1.75
BINS = 128


def make_tables():
    # The fourth lane is -min(CoC radius) in pixels. A nonnegative
    # alpha, including any ordinary RGBA input, leaves the pixel untouched.
    with np.errstate(invalid="ignore"):
        radius = -np.arange(65536, dtype=np.uint16).view(np.float16).astype(np.float32)
        radius = np.clip(np.nan_to_num(radius, nan=0., neginf=0., posinf=0.), 0., 256.)
    # One spatial response across quality changes at checkpoint boundaries.
    gate = np.clip((radius - 4.5) / 7.5, 0., 1.)
    sigma = np.minimum(MAX_SIGMA, (radius / 17.)**1.06 * gate**2 * (3 - 2 * gate))
    bins = np.round(sigma * (BINS / MAX_SIGMA)).astype(np.uint8)
    bins[sigma < .23] = 0
    table = np.zeros((BINS + 1, RADIUS + 1, RADIUS + 1), dtype=np.float32)
    y, x = np.mgrid[-RADIUS:RADIUS+1, -RADIUS:RADIUS+1]
    for i in range(1, BINS + 1):
        s = MAX_SIGMA * i / BINS
        kernel = np.exp(-(x*x + y*y) / (2*s*s))
        table[i] = (kernel / kernel.sum())[RADIUS:, RADIUS:]
    return bins, table


KERNELS = make_tables()


@njit(parallel=True)
def reconstruct(rgba, half, bins, kernels):
    """Symmetric pair weights keep the integrated scene-linear light constant.

    Use the smaller of the two proposed weights for each pair. The remainder
    stays at the source, also at image boundaries. Focused silhouettes can
    neither send nor receive light. Each output is a convex combination.
    """
    height, width = rgba.shape[:2]
    result = np.empty((height, width, 3), np.float32)
    for y in prange(height):
        for x in range(width):
            index = bins[rgba[y, x, 3]]
            r, g, b = half[rgba[y, x, 0]], half[rgba[y, x, 1]], half[rgba[y, x, 2]]
            rr, gg, bb = r, g, b
            if index:
                for v in range(max(0, y - RADIUS), min(height, y + RADIUS + 1)):
                    dy = abs(v - y)
                    for u in range(max(0, x - RADIUS), min(width, x + RADIUS + 1)):
                        other = bins[rgba[v, u, 3]]
                        if other:
                            dx = abs(u - x)
                            w = min(kernels[index, dy, dx], kernels[other, dy, dx])
                            rr += w * (half[rgba[v, u, 0]] - r)
                            gg += w * (half[rgba[v, u, 1]] - g)
                            bb += w * (half[rgba[v, u, 2]] - b)
            result[y, x, 0] = rr
            result[y, x, 1] = gg
            result[y, x, 2] = bb
    return result
