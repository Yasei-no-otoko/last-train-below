# SPDX-License-Identifier: MIT
"""Export the nine guide PNGs from five station frames and one synthetic test frame."""
from argparse import ArgumentParser, Namespace
from dataclasses import replace
import importlib.util
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

import cv2
import numpy as np
from PIL import Image

import capture
from capture import HEIGHT, ROOT, WIDTH, digest
from compose import PAIRS, Plates
from graphics import CENTER, END, TOP


WORK = ROOT / "build/plates"
KNOT = 143
OFFSETS = {name: i for _, i, left, right, _ in PAIRS for name in (left, right)}
OFFSETS["mask"] = PAIRS[0][1]
SINGLES = tuple(replace(r, start=r.start + OFFSETS[r.name], frames=1)
                for r in capture.RUNS if r.name in OFFSETS)


class Singles(Plates):
    """Keep the original clip indices for the common frame and examples methods."""

    def __init__(self, raw, knot):
        self.plates = {}
        for name, i in OFFSETS.items():
            pixels = np.fromfile(raw / (name + ".rgba16f"), dtype="<u2")
            self.plates[name] = {i: pixels.reshape(HEIGHT, WIDTH, 4)}
        self.knot = {KNOT: knot}


def stage(args, folder):
    # CMake's standalone tree keeps the shaders alongside the packaged player.
    # Copy only into an isolated staging directory. Both inputs remain untouched.
    packaged = args.package or args.native
    player = folder / "player"
    shaders = player / "shaders"
    shaders.mkdir(parents=True)
    for name in ("LastTrainBelow.exe", "OitDemo.exe", "mark.ico"):
        shutil.copyfile(args.native / name, player / name)
    if args.package:
        if digest(player / "LastTrainBelow.exe") != digest(packaged / "LastTrainBelow.exe"):
            raise ValueError("The private build and packaged player differ")
        # Browser-only atlases and the interactive HUD never enter a film frame.
        for name in ("rail.bin", "ao-bent.bin", "ao-occluder.bin"):
            if digest(ROOT / "web/assets" / name) != digest(packaged / "assets" / name):
                raise ValueError(f"Different packaged asset {name}")
    for path in (packaged / "shaders").iterdir():
        if path.suffix in (".dxil", ".spv"):
            shutil.copyfile(path, shaders / path.name)
    return player


def station(args, player, folder):
    # Reuse the reel's snapshot compiler, validation and camera command. Isolate
    # its module-level paths so a guide update cannot replace any reel capture.
    previous = capture.WORK, capture.RAW, capture.RUNS
    try:
        capture.WORK, capture.RAW, capture.RUNS = folder, folder / "raw", SINGLES
        capture.snapshot(player, args.shaderc, args.dxc)
        if not args.prepare_only:
            capture.capture(args.api, 8, None)
        return capture.RAW
    finally:
        capture.WORK, capture.RAW, capture.RUNS = previous


def knot_frame(args, player, folder):
    spec = importlib.util.spec_from_file_location("oit_demo", ROOT / "tools/oit-demo.py")
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    demo.BUILD = folder
    demo.build_shaders(args.dxc, args.shaderc)
    # Use the player build for both shared entry points. Only the test mesh
    # needs custom vertex, draw-order and resolve programs.
    for shader in ("OitInsertPS", "filmAccumulate"):
        for suffix in (".dxil", ".spv"):
            name = shader + suffix
            shutil.copyfile(player / "shaders" / name, folder / name)
    if args.prepare_only:
        return None
    raw = folder / "raw"
    raw.mkdir()
    demo.capture(Namespace(player=player / "OitDemo.exe", api=args.api, out=folder), [KNOT], raw)
    dst = folder / f"{KNOT:04d}.png"
    demo.plate(raw / f"{KNOT:04d}.rgba16f", demo.labels(args.api)).save(dst, compress_level=2)
    return dst


def export(plates, staging, destination):
    plates.examples(staging)
    images = sorted(staging.glob("*.png"))
    if len(images) != 9:
        raise ValueError("Expected nine guide images")
    for path in images:
        size = (CENTER, END - TOP) if path.name.startswith("02-") else (WIDTH, HEIGHT)
        with Image.open(path) as image:
            if image.format != "PNG" or image.mode != "RGB" or image.size != size:
                raise ValueError(f"Invalid guide image {path.name}")
            image.verify()
    destination.mkdir(parents=True, exist_ok=True)
    for path in images:
        shutil.copyfile(path, destination / path.name)
        print(digest(path), path.name)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=WORK / "review")
    p.add_argument("--native", type=Path, default=ROOT / "build/native")
    p.add_argument("--package", type=Path, help="Use the matching staged player's shaders")
    p.add_argument("--shaderc", type=Path, default=ROOT / "build/shaderc/release/below-shaderc.exe")
    p.add_argument("--dxc", default=shutil.which("dxc"))
    p.add_argument("--api", choices=("dx12", "vulkan"), default="dx12")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--prepare-only", action="store_true", help="Check inputs and compile without rendering")
    mode.add_argument("--from-reel", action="store_true", help="Read existing full captures on the CPU")
    p.add_argument("--oit", type=Path, default=ROOT / "build/oit-demo/output",
                   help="Audited OIT output for --from-reel")
    args = p.parse_args()
    if not args.from_reel and not args.dxc:
        p.error("Supply --dxc or put DXC on PATH")
    cv2.setNumThreads(3)
    WORK.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=WORK) as tmp:
        folder = Path(tmp)
        if args.from_reel:
            plates = Plates(args.oit, preview=True)
            if plates.api != args.api:
                p.error("The recorded backend does not match --api")
        else:
            player = stage(args, folder)
            raw = station(args, player, folder / "station")
            knot = knot_frame(args, player, folder / "mesh")
            if args.prepare_only:
                print("Inputs prepared. No renderer launched.")
                return
            plates = Singles(raw, knot)
        export(plates, folder / "review", args.out)
        print(args.out)


if __name__ == "__main__":
    main()
