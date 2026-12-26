# SPDX-License-Identifier: MIT
"""Recompute and verify the affine sun, shadow texel and fog permutations."""

import argparse
import os
from pathlib import Path
import re

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import numpy as np

NATIVE = Path(__file__).resolve().parents[1] / "native"


def standardize(x):
    return (x - x.mean(0)) / x.std(0)


def basis(x):
    # Additional angular harmonics distinguish an uncorrelated coordinate
    # from a repeated nonlinear pattern. The half-pupil lies in [-0.5,0.5].
    phase = 2 * np.pi * x
    return standardize(np.column_stack((x, x * x, np.sin(phase), np.cos(phase))))


def fog_distance(stride, n):
    # An integer shutter/fog frequency (a,b) aliases iff a+b*stride = 0 mod n.
    b = np.arange(1, int(np.sqrt(n)) + 1)
    a = (stride * b + n // 2) % n - n // 2
    return np.min(a * a + b * b)


def choose(source, observed):
    n = len(source)
    i = np.arange(n)
    a, b = standardize(source), standardize(observed)
    candidates = []
    # By inversion, opposite strides with reflected offsets have equal scores.
    # Higher-order features are compared only after screening linear scores.
    spectrum = np.fft.rfft(a, axis=0)
    for step in range(1, n // 2, 2):
        if n <= 256:
            # Retain the original direct search for the four published sets.
            values = a[(step * i[None, :] + i[:, None]) % n]
            corr = np.abs(values.transpose(0, 2, 1) @ b / n)
        else:
            if a.shape[1] == 1 and fog_distance(step, n) < 0.64 * n:
                continue
            # Compute the correlations for all offsets at once.
            series = b[(pow(step, -1, n) * i) % n]
            other = np.fft.rfft(series, axis=0).conj()
            product = spectrum[:, :, None] * other[:, None, :]
            corr = np.abs(np.fft.irfft(product, n=n, axis=0) / n)
        score = np.max(corr, axis=(1, 2)) + 0.5 * np.sqrt(np.mean(corr**2, axis=(1, 2)))
        for j in np.argsort(score, kind="stable")[:8]:
            candidates.append((float(score[j]), step, int(j)))
    if n <= 256:
        # Equivalent shifts of the antithetic rows can tie to machine
        # precision. Keep the historic orientation when this happens.
        previous = {
            32: ((3, 2), (11, 17), (11, 5)),
            64: ((13, 29), (21, 17), (25, 33)),
            128: ((41, 66), (19, 12), (49, 54)),
            256: ((1, 2), (59, 232), (81, 64)),
        }[n][(observed.shape[1] - 5) // 2]
        assert any(
            (step, shift) == previous and abs(score - min(candidates)[0]) < 1e-12
            for score, step, shift in candidates
        )
        return previous
    aa, bb = basis(source), basis(observed)

    def score(item):
        linear, step, shift = item
        corr = aa[(i * step + shift) % n].T @ bb / n
        return linear + 0.18 * np.max(np.abs(corr)) + 0.25 * np.sqrt(np.mean(corr**2))

    return min(sorted(candidates)[:384], key=score)[1:]


def order(data):
    n = len(data)
    t = ((np.arange(n) + 0.5) / n - 0.5)[:, None]
    # A common scale keeps the angular statistics inside one period.
    camera = np.column_stack((data[:, :2], 0.5 * data[:, 2:4], t))
    observed = camera
    result = []
    for source in (camera[:, 2:4], camera[:, :2], t):
        step, shift = choose(source, observed)
        result.extend((step, shift))
        rows = (np.arange(n) * step + shift) % n
        assert len(np.unique(rows)) == n
        observed = np.column_stack((observed, source[rows]))
    corr = np.corrcoef(observed, rowvar=False)
    return tuple(result), np.max(np.abs(np.triu(corr, 1)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--emit", action="store_true", help="print C++ cases without checking beam.hpp"
    )
    args = parser.parse_args()
    images = (NATIVE / "film_samples.hpp").read_text(encoding="utf-8")
    beam = "" if args.emit else (NATIVE / "beam.hpp").read_text(encoding="utf-8")
    for n in (32, 64, 128, 256, 512, 1024):
        lines = images.split(f"// {n} samples\n", 1)[1].splitlines()[: n // 2]
        x = np.array(
            [
                [float(v) for v in re.findall(r"(-?\d+\.\d+e[+-]\d+)f", line)]
                for line in lines
            ]
        )
        assert x.shape == (n // 2, 4)
        # The legacy search read the printed decimals as doubles. Later
        # sets use the exact binary32 positions used in the renderer.
        if n >= 512:
            x = x.astype("f4").astype("f8")
        values, worst = order(np.vstack((x, -x[::-1])))
        assert worst < (0.8 / np.sqrt(n) if n >= 512 else 0.25)
        if n >= 512:
            assert fog_distance(values[4], n) >= 0.64 * n
        if args.emit:
            print(f"case {n}: order={{{', '.join(map(str, values))}}}; break;")
        else:
            match = re.search(rf"case\s+{n}:\s*order=\{{([^}}]+)\}}", beam)
            assert match and tuple(map(int, match[1].split(","))) == values, (n, values)
            print(f"{n:4} spp, max camera/light |correlation| {worst:.6f}")


if __name__ == "__main__":
    main()
