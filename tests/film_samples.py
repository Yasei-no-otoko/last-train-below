# SPDX-License-Identifier: MIT
"""Read the C++ tables independently and compare camera response against the analytic integral."""

import argparse
from hashlib import sha256
import os
import re
from math import gcd
from itertools import chain
from pathlib import Path

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import numpy as np
from scipy.special import j1, ndtri
from scipy.stats import qmc

HEADER = Path(__file__).resolve().parents[1] / "native" / "film_samples.hpp"
COUNTS = (32, 64, 128, 256, 512, 1024)


def read_half(n):
    src = HEADER.read_text(encoding="utf-8")
    rows = src.split(f"// {n} samples\n", 1)[1].splitlines()[: n // 2]
    half = np.array(
        [[float(v) for v in re.findall(r"(-?\d+\.\d+e[+-]\d+)f", r)] for r in rows],
        dtype="f4",
    )
    assert half.shape == (n // 2, 4)
    return half


def baked(n):
    half = read_half(n)
    # Convert physical aperture Y-up to screen Y-down. We keep the unit radius here.
    half[:, 3] *= -1
    x = np.vstack([half, -half[::-1]])
    return np.column_stack([x, (np.arange(n) + 0.5) / n - 0.5])


def prior(n):
    """Reconstruct the original FP32 paired Halton/annulus pattern."""
    f = np.float32

    def inverse(i, base):
        x, weight = f(0), f(1)
        while i:
            weight = f(weight / f(base))
            x += weight * f(i % base)
            i //= base
        return x - f(0.5)

    def sine(x):
        # Mirror the range reduction and finite polynomial in core/math3.h.
        pi, tau = f(np.pi), f(2 * np.pi)
        r = x - tau * np.floor(x * (f(1) / tau) + f(0.5))
        r = np.minimum(pi - r, np.maximum(-pi - r, r))
        z = r * r
        return r * (
            f(1)
            + z
            * (
                f(-0.1666666664)
                + z
                * (
                    f(0.0083333294)
                    + z
                    * (f(-0.00019840874) + z * (f(2.7525562e-6) - z * f(2.3889859e-8)))
                )
            )
        )

    m = n // 2
    i = np.arange(n) // 2
    stride = 1 + int(f(0.41421356) * f(m))
    while gcd(stride, m) != 1:
        stride += 1
    sign = np.where(np.arange(n) % 2 == 0, 1.0, -1.0).astype("f4")
    r = sign * np.sqrt(((i * stride % m).astype("f4") + f(0.5)) / f(m))
    angle = i.astype("f4") * f(2.39996322973)
    x = np.array([inverse(j + 1, 2) for j in i])
    y = np.array([inverse(j + 1, 3) for j in i])
    return np.column_stack(
        [
            sign * x,
            sign * y,
            r * sine(angle + f(np.pi * 0.5)),
            -r * sine(angle),
            (np.arange(n) + 0.5) / n - 0.5,
        ]
    )


def disk(radius):
    z = 2 * np.pi * radius
    return np.divide(2 * j1(z), z, out=np.ones_like(z), where=z != 0)


def check(x):
    n = len(x)
    assert np.all(np.isfinite(x))
    assert np.all(np.abs(x[:, :2]) < 0.5)
    assert np.all(np.linalg.norm(x[:, 2:4], axis=1) <= 1)
    np.testing.assert_array_equal(x, -x[::-1])
    np.testing.assert_array_equal(np.diff(x[:, 4]), np.full(n - 1, 1 / n))
    cov = x.T @ x / n
    target = np.diag([1 / 12, 1 / 12, 0.25, 0.25, (1 - 1 / n**2) / 12])
    np.testing.assert_allclose(cov, target, atol=2e-8, rtol=0)
    corr = np.max(np.abs(np.triu(np.corrcoef(x, rowvar=False), 1)))
    assert corr < 1e-7
    worst = 0
    for i, limit in [(0, 0.46), (2, 0.39)]:
        p = x[:, i : i + 2]
        if i == 2:
            p = p * 0.5
        dist = np.abs(p[:, None, :] - p[None, :, :])
        if i == 0:
            dist = np.minimum(dist, 1 - dist)
        d2 = np.sum(dist**2, axis=-1)
        np.fill_diagonal(d2, np.inf)
        assert d2.min() * n > 0.55**2
        r = int(limit * np.sqrt(n))
        k = np.array(
            [
                (a, b)
                for a in range(-r, r + 1)
                for b in range(-r, r + 1)
                if 0 < a * a + b * b <= n * limit**2
            ]
        )
        ideal = 0 if i == 0 else disk(0.5 * np.linalg.norm(k, axis=1))
        measured = np.exp((2j * np.pi) * (p @ k.T)).mean(axis=0)
        worst = max(worst, n * np.max(np.abs(measured - ideal) ** 2))
    assert worst < 1e-9
    print(
        f"{n:3d} samples, max constrained power {worst:.3g}, max cross-correlation {corr:.3g}"
    )


def probes():
    # Held-out scrambled Sobol integration of the squared transfer error.
    # For a Gaussian glint of width sigma, normalized squared Fourier
    # amplitude is a Gaussian of stddev 1/(sqrt(8)*pi*sigma).
    u = qmc.Sobol(6, scramble=True, seed=47217).random_base2(15)
    sigma = np.take(np.array([0.25, 0.50, 0.75]), (u[:, 2] * 3).astype(int))
    f = ndtri(u[:, :2]) / (np.sqrt(8.0) * np.pi * sigma[:, None])
    length = np.linalg.norm(f, axis=1)
    for name, rmin, rmax, mmin, mmax in [
        ("sensor", 0, 0, 0, 0),
        ("defocus", 0.5, 9, 0, 0),
        ("motion", 0, 0, 1, 18),
        ("combined", 0.5, 8, 1, 14),
        ("extreme", 9, 28, 3, 25),
    ]:
        radius = (rmin + (rmax - rmin) * u[:, 3]) * np.where(u[:, 5] > 0.5, 1.0, -1.0)
        extent = mmin + (mmax - mmin) * u[:, 4]
        temporal = extent * np.cos(4 * np.pi * u[:, 5]) * length
        k = np.column_stack([f, radius[:, None] * f, temporal])
        exact = (
            np.sinc(f[:, 0])
            * np.sinc(f[:, 1])
            * disk(np.abs(radius) * length)
            * np.sinc(temporal)
        )
        yield name, k, exact


def wide_glints():
    """Stationary defocused highlights at close-up radii, independent of the fit."""
    u = qmc.Sobol(4, scramble=True, seed=178243).random_base2(15)
    for low, high in ((8, 20), (20, 48)):
        radius = (low + (high - low) * u[:, 2]) * np.where(u[:, 3] > 0.5, 1.0, -1.0)
        for sigma in (0.5, 1.0):
            f = ndtri(u[:, :2]) / (np.sqrt(8.0) * np.pi * sigma)
            k = np.column_stack((f, radius[:, None] * f, np.zeros(len(f))))
            target = (
                np.sinc(f[:, 0])
                * np.sinc(f[:, 1])
                * disk(abs(radius) * np.linalg.norm(f, axis=1))
            )
            yield f"wide-{low}-{sigma}", k, target


def error(x, k, exact):
    total = 0
    for i in range(0, len(k), 1024):
        phase = 2 * np.pi * (x @ k[i : i + 1024].T)
        real = np.cos(phase).mean(axis=0) - exact[i : i + 1024]
        imag = np.sin(phase).mean(axis=0)
        total += np.sum(real * real + imag * imag)
    return np.sqrt(total / len(k))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--optical", action="store_true", help="compare 32,768 probes per test case"
    )
    args = parser.parse_args()
    # Check the exact 240 original four-float rows, independent of formatting.
    legacy = np.vstack([read_half(n) for n in (32, 64, 128, 256)]).astype("<f4")
    assert sha256(legacy.tobytes()).hexdigest() == (
        "3d61b9e31afe7d7e1c0433e5283829213fae972d3710eabba444a8bdd8acd0b9"
    )
    for n in COUNTS:
        x = baked(n)
        check(x)
        if args.optical:
            old = prior(n)
            for name, k, exact in chain(probes(), wide_glints() if n >= 256 else ()):
                a, b = error(old, k, exact), error(x, k, exact)
                print(f"  {name:10s} {a:.5f} -> {b:.5f} ({100 * (b / a - 1):+.1f}%)")
                # Wide fast glints at finite sample budgets can still be noisy.
                if n >= 512 or name in ("sensor", "defocus", "motion"):
                    assert b < a
                elif name == "combined" and n >= 64:
                    assert b < a
                else:
                    assert b < 1.04 * a


if __name__ == "__main__":
    main()
