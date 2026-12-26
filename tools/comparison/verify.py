# SPDX-License-Identifier: MIT
"""Decode all pictures, check timing and source identity, and save a review sheet."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path
import runpy

import av
import cv2
import numpy as np

from capture import BYTES, FPS, HEIGHT, RAW, ROOT, WIDTH, WORK, digest, save
from compose import COUNT, MOVIE, PAIRS, PNG, SAMPLES, read, write_png
from graphics import difference


# This utility already parses both the MP4 nclx box and the elementary H.264
# stream independently. Use the same signals to check both publications.
AUDIT = runpy.run_path(str(ROOT / "tools/oit-audit.py"))
CUTS = (0, 60, 150, 225, 300, 540, 630, 750, 840, COUNT)
CONTENT = np.s_[37:241, :]


def decode(movie, review):
    frames, thumbnails = [], []
    with av.open(str(movie)) as container:
        assert len(container.streams) == len(container.streams.video) == 1
        video = container.streams.video[0]
        codec = video.codec_context
        assert (codec.name, codec.format.name) == ("h264", "yuv420p")
        assert (codec.width, codec.height) == (WIDTH, HEIGHT)
        assert video.average_rate == FPS
        assert video.duration * video.time_base == Fraction(COUNT, FPS)
        for i, frame in enumerate(container.decode(video)):
            assert frame.pts * frame.time_base == Fraction(i, FPS), f"Bad timestamp at {i}"
            assert (frame.color_primaries, frame.color_trc, frame.colorspace, frame.color_range) == (
                1, 1, 1, 1)
            frames.append(AUDIT["luma"](frame))
            if i in SAMPLES:
                bgr = frame.to_ndarray(format="bgr24")
                if i in (113, 443, 657):
                    write_png(review / f"decoded-{i:04d}.png", bgr)
                thumbnails.append(cv2.resize(bgr, (704, 396), interpolation=cv2.INTER_AREA))
    assert len(frames) == COUNT
    sheet = np.vstack([np.hstack(thumbnails[i:i+2]) for i in range(0, len(thumbnails), 2)])
    write_png(review / "comparison-sheet.png", sheet)
    return frames


def check_sources(frames, manifest):
    def test(i):
        path = PNG / f"{i:04d}.png"
        assert digest(path) == manifest["frames"][i], f"Changed source image {i}"
        source = AUDIT["reference"](path)
        nearest = min((float(abs(frames[k][CONTENT] - source[CONTENT]).mean()), k)
                      for k in range(max(0, i-1), min(COUNT, i+2)))
        assert nearest[1] == i, f"Source {i} matches decoded frame {nearest[1]}"
        return nearest[0], float(abs(frames[i] - source).mean())

    with ThreadPoolExecutor(max_workers=4) as pool:
        errors = np.array(list(pool.map(test, range(COUNT))))
    assert np.max(errors) < 2.5, np.max(errors)
    changes = []
    for start, stop in zip(CUTS, CUTS[1:]):
        motion = [float(cv2.absdiff(frames[i-1][CONTENT], frames[i][CONTENT]).mean())
                  for i in range(start + 1, stop)]
        ratios = [m / max(1e-6, float(np.median(motion[max(0, i-4):i+5])))
                  for i, m in enumerate(motion)]
        assert min(motion) > 0.01, f"Repeated frame in shot at {start}"
        changes.append({"first_frame": start, "frames": stop - start,
                        "motion_to_local_median_range": [min(ratios), max(ratios)],
                        "adjacent_luma_mae_range": [min(motion), max(motion)]})
    return {
        "max_quarter_size_picture_luma_mae": float(errors[:, 0].max()),
        "max_quarter_size_frame_luma_mae": float(errors[:, 1].max()),
        "nearest_source_matches": len(errors),
        "shots": changes,
    }


def check_transform(review):
    # Exercise the independent, array-based native still developer against
    # the film's binary16 lookup path. Float rounding can differ by one code.
    develop = runpy.run_path(str(ROOT / "tools/stills.py"))["develop"]
    results = {}
    for tag, index, left, right, _ in PAIRS:
        samples = [(left, "before"), (right, "after")]
        if tag == "01-cortao":
            samples.append(("mask", "visibility"))
        for plate, role in samples:
            with (RAW / (plate + ".rgba16f")).open("rb") as src:
                src.seek(index * BYTES)
                ref, _ = develop(src.read(BYTES), WIDTH, HEIGHT, plate != "mask")
            image = cv2.imread(str(review / f"{tag}-{role}.png"))
            delta = cv2.absdiff(image, np.asarray(ref)[:, :, ::-1])
            assert delta.max() <= 1, f"Wrong display transform on {plate}"
            results[plate] = int(delta.max())
    return results


def check_samples(review):
    stats = {}
    for name, gain in (("01-cortao", 6), ("03-caustics", 3), ("02-test-mesh", 1)):
        a = cv2.imread(str(review / f"{name}-before.png"))
        b = cv2.imread(str(review / f"{name}-after.png"))
        assert a is not None and b is not None and a.shape == b.shape
        delta = cv2.absdiff(a, b)
        assert delta.mean() > 0.05, f"Missing visual difference in {name}"
        if gain > 1:
            amplified = cv2.imread(str(review / f"{name}-difference-x{gain}.png"))
            assert np.array_equal(amplified, difference(a, b, gain))
        stats[name] = {
            "size": [a.shape[1], a.shape[0]],
            "mean_abs_rgb_change_8bit": float(delta.mean()),
            "p99_abs_rgb_change_8bit": float(np.percentile(delta, 99)),
            "gain": gain,
            "fraction_channels_clipped_after_gain": float((delta > 255 / gain).mean()),
        }
    return stats


def main():
    if not __debug__:
        raise RuntimeError("Checks require Python assertions enabled")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path, nargs="?", default=WORK / "output")
    output = p.parse_args().folder
    cv2.setNumThreads(1)
    movie = output / MOVIE
    manifest = read(WORK / "assembly.json")
    assert read(output / "inputs.json") == manifest["inputs"]
    assert len(manifest["frames"]) == COUNT
    report = {
        "file": MOVIE, "sha256": digest(movie), "bytes": movie.stat().st_size,
        "frames": COUNT, "fps": FPS, "duration_seconds": COUNT / FPS,
        "size": [WIDTH, HEIGHT], "codec": "H.264 yuv420p", "audio_tracks": 0,
        "all_pts_exact": True, **AUDIT["check_colors"](movie),
    }
    review = output / "review"
    report["max_channel_error_vs_stills"] = check_transform(review)
    report["sample_comparisons"] = check_samples(review)
    frames = decode(movie, review)
    report.update(check_sources(frames, manifest))
    save(output / "audit.json", report)
    print("Verified", movie, report["sha256"])


if __name__ == "__main__":
    main()
