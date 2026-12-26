"""Measure reconstruction against a costlier, finite-sample reference at 4K.

This runs the GPU capture path. The CPU-only tests live in film_test.py.
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys

import numba
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from film_color import HALF
from film_denoise import KERNELS, reconstruct
from stills import tone

WIDTH, HEIGHT = 3840, 2160
CROPS = {
    "whole": np.s_[:, :],
    "reflections": np.s_[469:920, 989:1870],
    "near_head": np.s_[1000:1350, 1480:1700],
    "flank": np.s_[780:1390, 1830:2910],
    "background": np.s_[10:360, 70:2700],
}


def capture(exe, api, frame, samples):
    cmd = [exe, "--api", api, "--width", str(WIDTH), "--height", str(HEIGHT),
           "--film", "--start", str(frame), "--frames", "1",
           "--samples", str(samples), "--capture", "-"]
    raw = subprocess.check_output(cmd)
    if len(raw) != WIDTH * HEIGHT * 8:
        raise ValueError("Unexpected RGBA16F frame size")
    return np.frombuffer(raw, dtype="<u2").reshape(HEIGHT, WIDTH, 4)


def preview(rgb):
    # Same still-image shoulder and sRGB transfer as tools/stills.py.
    # Measure before rounding the values to integer colour codes.
    a = tone(tone(rgb, 1., 1000. / 203.), .4, 1.)
    return np.where(a <= .0031308, 12.92 * a, 1.055 * np.maximum(0., a)**(1 / 2.4) - .055) * 255.


def rms(a, b):
    return float(np.sqrt(np.mean((a - b)**2, dtype=np.float64)))


def measure(source):
    rgb = HALF[source[:, :, :3]]
    output = reconstruct(source, HALF, *KERNELS)
    if not np.isfinite(output).all():
        raise ValueError("Non-finite output")
    support = HALF[source[:, :, 3]]
    if support.max() > 0 or not np.isfinite(support).all():
        raise ValueError("This player has no offline lens metadata")
    mask = support >= -4.5
    np.testing.assert_array_equal(rgb[mask], output[mask])
    a = rgb.sum((0, 1), dtype=np.float64)
    b = output.sum((0, 1), dtype=np.float64)
    np.testing.assert_allclose(a, b, rtol=1e-6)
    return preview(rgb), preview(output), {
        "protected": int(mask.sum()), "maximumRelativeFluxError": max(abs(b - a) / a).item()
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--renderer", type=Path, default=ROOT / "build/native/LastTrainBelow.exe")
    p.add_argument("--api", choices=["dx12", "vulkan"], default="dx12")
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    numba.set_num_threads(min(16, numba.config.NUMBA_NUM_THREADS))
    results = {"api": args.api, "checks": {}}

    def read(frame, n):
        return capture(args.renderer, args.api, frame, n)

    for frame, samples, crops in [
        (770, 256, [np.s_[710:1250, 1050:2960]]),
        (2065, 512, [np.s_[1010:1072, 1800:1860], np.s_[1010:1072, 1980:2040]]),
    ]:
        before, after, record = measure(read(frame, samples))
        record["samples"] = samples
        record["detailRms"] = [rms(before[area], after[area]) for area in crops]
        results["checks"][str(frame)] = record
        print(frame, record, flush=True)

    reference = preview(HALF[read(1536, 4096)[:, :, :3]])
    for n in [512, 1024]:
        before, after, record = measure(read(1536, n))
        record["rms"] = {name: [rms(before[r], reference[r]), rms(after[r], reference[r])]
                         for name, r in CROPS.items()}
        results[f"frame1536at{n}"] = record
        print(1536, n, record, flush=True)
        if record["rms"]["whole"][1] >= record["rms"]["whole"][0]:
            raise ValueError("Reconstruction increased full-frame error")
    if args.output:
        args.output.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
