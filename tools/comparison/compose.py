# SPDX-License-Identifier: MIT
"""Assemble the 30-second silent comparison from native and synthetic captures."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

import cv2
import numpy as np

from capture import BYTES, FPS, HEIGHT, RAW, ROOT, RUNS, WIDTH, WORK, digest, save
import graphics as art


MOVIE = "Last-Train-Below-Rendering-Studies-1080p30.mp4"
COUNT = 900
PNG = WORK / "frames"
SAMPLES = (31, 113, 193, 267, 350, 443, 579, 657, 798, 875)
PAIRS = (("01-cortao", 55, "no-ao", "contact", 6),
         ("03-caustics", 117, "legacy", "snell", 3))


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def write_png(path, frame):
    if not cv2.imwrite(str(path), frame, [cv2.IMWRITE_PNG_COMPRESSION, 1]):
        raise RuntimeError(f"Failed to write {path}")


class Plates:
    def __init__(self, oit, preview):
        self.plates = {}
        self.inputs = {}
        stamp = digest(WORK / "snapshot.json")
        setup = read(RAW / "intro.json")["capture"]
        self.api = setup["api"]
        for run in RUNS:
            path = RAW / (run.name + ".rgba16f")
            row = read(RAW / (run.name + ".json"))
            expected = dict(snapshot=stamp, sample_count=setup["sample_count"], api=self.api,
                            fps=FPS, width=WIDTH, height=HEIGHT, shutter=144, **asdict(run))
            if row["capture"] != expected or path.stat().st_size != run.frames * BYTES:
                raise ValueError(f"Capture metadata mismatch for {run.name}")
            if not preview and digest(path) != row["sha256"]:
                raise ValueError(f"Changed capture for {run.name}")
            self.inputs[run.name] = row
            self.plates[run.name] = np.memmap(path, mode="r", dtype="<u2",
                                              shape=(run.frames, HEIGHT, WIDTH, 4))
        self.knot = [oit / "frames" / f"{i:04d}.png" for i in range(240)]
        report = read(oit / "audit.json")
        if (report["frames"], report["fps"], report["backend"], report["size"]) != (
                240, FPS, self.api, [WIDTH, HEIGHT]):
            raise ValueError("Use an audited, matching OIT capture")
        if not preview:
            if report["sha256"] != digest(oit / report["file"]):
                raise ValueError("OIT movie changed after audit")
            h = hashlib.sha256()
            for p in self.knot:
                h.update(bytes.fromhex(digest(p)))
            self.inputs["oit"] = dict(audit=report, plate_digest=h.hexdigest())

    def frame(self, name, i):
        return art.display(self.plates[name][i], name == "mask")

    def compose(self, index):
        if index < 60:
            return art.bookend(self.frame("intro", index), True, self.api)
        if index < 300:
            i = index - 60
            mask = self.frame("mask", i) if 90 <= i < 165 else None
            off = self.frame("no-ao", i) if mask is None else None
            return art.ambient(i, self.frame("contact", i), off, mask)
        if index < 540:
            picture = cv2.imread(str(self.knot[index - 300]), cv2.IMREAD_COLOR)
            if picture is None or picture.shape != (HEIGHT, WIDTH, 3):
                raise ValueError("Missing or malformed OIT capture")
            return art.transparency(picture)
        i = index - 540
        if i < 300:
            return art.caustics(i, self.frame("legacy", i), self.frame("snell", i))
        return art.bookend(self.frame("snell", i), False, self.api)

    def examples(self, review):
        review.mkdir(parents=True, exist_ok=True)
        for tag, index, left, right, scale in PAIRS:
            a, b = self.frame(left, index), self.frame(right, index)
            write_png(review / f"{tag}-before.png", a)
            write_png(review / f"{tag}-after.png", b)
            write_png(review / f"{tag}-difference-x{scale}.png", art.difference(a, b, scale))
        write_png(review / "01-cortao-visibility.png", self.frame("mask", PAIRS[0][1]))
        knot = cv2.imread(str(self.knot[143]))
        write_png(review / "02-test-mesh-before.png", knot[art.TOP:art.END, :art.CENTER])
        write_png(review / "02-test-mesh-after.png", knot[art.TOP:art.END, art.CENTER:])


def encode(ffmpeg, output):
    if not ffmpeg:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    target = output / MOVIE
    tmp = target.with_suffix(".partial.mp4")
    subprocess.run([ffmpeg, "-v", "error", "-y", "-framerate", str(FPS), "-start_number", "0",
        "-i", PNG / "%04d.png", "-frames:v", str(COUNT), "-an", "-c:v", "libx264",
        "-preset", "slow", "-threads", "6", "-crf", "14", "-vf",
        "scale=out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd,format=yuv420p,"
        "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=limited",
        "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
        "-color_trc", "bt709", "-color_range", "tv", "-g", "60",
        "-x264-params", "colorprim=bt709:transfer=bt709:colormatrix=bt709:fullrange=off",
        "-movflags", "+faststart+write_colr", tmp], check=True)
    subprocess.run([ffmpeg, "-v", "error", "-xerror", "-i", tmp, "-f", "null", "-"], check=True)
    tmp.replace(target)
    print(target, flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--oit", type=Path, default=ROOT / "build/oit-demo/output")
    p.add_argument("--out", type=Path, default=WORK / "output")
    p.add_argument("--ffmpeg", default=shutil.which("ffmpeg"))
    p.add_argument("--workers", type=int, default=4)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--preview", action="store_true", help="Render ten preview frames only")
    mode.add_argument("--encode-only", action="store_true", help="Reuse lossless composite frames")
    args = p.parse_args()
    cv2.setNumThreads(1)
    args.out.mkdir(exist_ok=True, parents=True)
    if args.encode_only:
        manifest = read(WORK / "assembly.json")
        if len(manifest["frames"]) != COUNT or any(
                digest(PNG / f"{i:04d}.png") != sha for i, sha in enumerate(manifest["frames"])):
            raise ValueError("Recompose the incomplete or changed sequence")
    else:
        print("Checking inputs", flush=True)
        plates = Plates(args.oit, args.preview)
        destination = WORK / "preview" if args.preview else PNG
        destination.mkdir(exist_ok=True)
        plates.examples((destination if args.preview else args.out) / "review")

        def render(i):
            path = destination / f"{i:04d}.png"
            write_png(path, plates.compose(i))
            return digest(path)

        frames = []
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for sha in pool.map(render, SAMPLES if args.preview else range(COUNT)):
                frames.append(sha)
                if len(frames) % 90 == 0:
                    print(f"Composited {len(frames)} / {COUNT}", flush=True)
        if args.preview:
            print(destination)
            return
        manifest = {"inputs": plates.inputs, "frames": frames}
        save(WORK / "assembly.json", manifest)
    encode(args.ffmpeg, args.out)
    save(args.out / "inputs.json", manifest["inputs"])


if __name__ == "__main__":
    main()
