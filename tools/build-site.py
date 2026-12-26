"""Stage a self-contained static player from a fixed file list."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import zlib

WEB = Path(__file__).resolve().parents[1] / "web"
PAGE = """index.html style.css mark.svg main.js sound.js gpu.js
gpu-pipelines.js gpu-resources.js pipeline.json studies.html studies.css studies.js""".split()
PLATES = """01-cortao-after 01-cortao-before 01-cortao-difference-x6 01-cortao-visibility
02-test-mesh-after 02-test-mesh-before 03-caustics-after 03-caustics-before
03-caustics-difference-x3""".split()
ASSETS = """arrival.jpg ao-bent.bin ao-occluder.bin ao-license.txt
scene.wasm rail.bin rail-web.bin fonts/Barlow-Bold.ttf
fonts/BarlowCondensed-SemiBold.ttf fonts/barlow-OFL.txt
fonts/barlowcondensed-OFL.txt""".split()
SOUNDS = "board hold home open prelude release station".split()
MODULES = """accumulate ao-filter ao-main ao-mip ao-pack blit blur caustic
display finish fish fog frame gather geometry lighting medium native-hud
ocean oit physical probe refract station sunlight temporal water""".split()


def inputs(preview: bool) -> dict[str, Path]:
    paths = [*PAGE, *(f"assets/{name}" for name in ASSETS),
             *(f"assets/studies/{name}.png" for name in PLATES),
             *(f"assets/audio/{s}.wav" for s in SOUNDS),
             *(f"shaders/{s}.wgsl" for s in MODULES)]
    if not preview or (WEB / "assets/film.mp4").exists():
        paths.append("assets/film.mp4")
    result = {}
    for name in sorted(paths):
        file = WEB / name
        # Never pick up local overrides, additional files, links or junctions.
        if (file.resolve(strict=True) != file or not stat.S_ISREG(file.lstat().st_mode)
                or not file.stat().st_size):
            raise ValueError(f"Invalid asset {name}")
        result[name] = file
    manifest = json.loads(result["pipeline.json"].read_text("utf-8"))
    pieces = {part for stage in manifest.values() for part in stage["parts"]}
    if pieces != set(MODULES):
        raise ValueError(f"Shader list differs from pipeline.json {pieces ^ set(MODULES)}")
    if zlib.decompress(result["assets/rail-web.bin"].read_bytes()) != result["assets/rail.bin"].read_bytes():
        raise ValueError("The two departure boards differ. Regenerate both with tools/rail.py.")
    if result["assets/scene.wasm"].read_bytes()[:8] != b"\x00asm\x01\x00\x00\x00":
        raise ValueError("Regenerate scene.wasm with tools/build-web.py")
    if "assets/film.mp4" in result:
        film = result["assets/film.mp4"]
        with film.open("rb") as stream:
            if stream.read(8)[4:] != b"ftyp" or film.stat().st_size > 25 * 1024**2:
                raise ValueError("Expected the small MP4 fallback. See docs/FILM.md.")
    main = result["main.js"].read_text("utf-8")
    if not preview and not re.search(r"^const hdrUrl = 'https://youtu\.be/[\w-]{11}';$", main, re.M):
        raise ValueError("Fill in the YouTube film ID or stage a preview with --preview.")
    return result


def digest(file: Path) -> str:
    h = hashlib.sha256()
    with file.open("rb") as src:
        for block in iter(lambda: src.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def build(destination: Path, preview: bool) -> None:
    dest = destination.resolve()
    if dest == WEB or WEB in dest.parents or dest.exists() or destination.is_symlink():
        raise ValueError("Choose a new output directory outside web. Existing builds are preserved.")
    files = inputs(preview)
    dest.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    root = hashlib.sha256()
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        staging = Path(temp) / "site"
        for name, source in files.items():
            target = staging / name
            target.parent.mkdir(parents=True, exist_ok=True)
            checksum = digest(source)
            shutil.copyfile(source, target)
            if digest(target) != checksum:
                raise RuntimeError(f"Failed copy of {name}")
            total += target.stat().st_size
            root.update(f"{checksum}  {name}\n".encode("utf-8"))
        if dest.exists():
            raise FileExistsError(dest)
        os.rename(staging, dest)
    print(f"{'Preview' if preview else 'Player'} | {len(files)} files | {total:,} bytes")
    print(f"SHA-256 of sorted checksums  {root.hexdigest()}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, default=Path("dist"))
    cli.add_argument("--preview", action="store_true",
                     help="Allow a missing preview film and an unset YouTube link for development")
    opts = cli.parse_args()
    build(opts.out, opts.preview)
