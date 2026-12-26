# SPDX-License-Identifier: MIT
"""Isolate a native build, compile the previous caustic field and capture aligned plates."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import shutil
import subprocess


ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
WORK = ROOT / "build/comparison"
RAW = WORK / "raw"
WIDTH, HEIGHT, FPS = 1920, 1080, 30
BYTES = WIDTH * HEIGHT * 8


@dataclass(frozen=True)
class Run:
    name: str
    start: int
    frames: int
    variant: str = "now"
    control: str = ""


RUNS = (
    Run("intro", 0, 60),
    Run("contact", 570, 240),
    Run("no-ao", 570, 240, control="--no-ao"),
    Run("mask", 570, 240, control="--ao-only"),
    Run("snell", 1530, 360),
    Run("legacy", 1530, 300, variant="then"),
)


def digest(file):
    with open(file, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def save(file, data):
    temp = file.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf8")
    temp.replace(file)


def identifiers():
    files = [WORK/"LastTrainBelow.exe"]
    for name in ("now", "then", "assets", "sources"):
        files.extend(p for p in (WORK/name).iterdir() if p.is_file() and p.suffix != ".hlsl")
    return {str(p.relative_to(WORK).as_posix()): digest(p) for p in sorted(files)}


def snapshot(native, compiler, dxc):
    now, old = WORK/"now", WORK/"then"
    assets, source = WORK/"assets", WORK/"sources"
    for dest in (now, old, assets, source):
        dest.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(native/"LastTrainBelow.exe", WORK/"LastTrainBelow.exe")
    shutil.copyfile(native/"mark.ico", source/"mark.ico")
    shutil.copyfile(compiler, source/"below-shaderc.exe")
    for path in (ROOT/"web/assets").glob("*.bin"):
        shutil.copyfile(path, assets/path.name)
    for name in ("frame", "refract", "caustic", "sunlight"):
        shutil.copyfile(ROOT/"web/shaders"/(name+".wgsl"), source/(name+".wgsl"))
    shutil.copyfile(ROOT/"web/pipeline.json", source/"pipeline.json")
    shutil.copyfile(HERE/"legacy-caustic.wgsl", source/"legacy-caustic.wgsl")
    for p in (native/"shaders").iterdir():
        if p.suffix in (".spv", ".dxil"):
            shutil.copyfile(p, now/p.name)
            shutil.copyfile(now/p.name, old/p.name)
    # The graph still clears the flux buffer and binds slots 0 through 2.
    # In this control the earlier analytic field ignores the extra SRV.
    baseline = source/"legacy.wgsl"
    code = "\n".join((source/f).read_text(encoding="utf8") for f in (
        "frame.wgsl", "legacy-caustic.wgsl"))
    baseline.write_text(code + """
@group(0) @binding(2) var<storage, read> incidentFlux: array<vec4u>;
@compute @workgroup_size(8,8) fn refractCS() {}
""", encoding="utf8")
    entries = subprocess.check_output([source/"below-shaderc.exe", baseline, old,
                                      "causticCS", "refractCS"], text=True)
    for line in entries.splitlines():
        name, stage, symbol = line.split()
        subprocess.run([dxc, "-T", stage+"_6_6", "-E", symbol, "-O3", "-HV", "2018",
                        "-Wno-conversion", "-Wno-parentheses-equality",
                        "-Fo", old/(name+".dxil"), old/(name+".hlsl")], check=True)
        if validator := shutil.which("spirv-val"):
            subprocess.run([validator, "--target-env", "vulkan1.2", old/(name+".spv")], check=True)
    hashes = identifiers()
    changed = sorted(p.name for p in now.iterdir()
                     if hashes["then/"+p.name] != hashes["now/"+p.name])
    expected = sorted(f"{shader}.{fmt}" for shader in ("causticCS", "refractCS")
                      for fmt in ("spv", "dxil"))
    if changed != expected:
        raise RuntimeError(f"Unexpected shader comparison: {changed}")
    for original in (native/"shaders").iterdir():
        if original.suffix in (".spv", ".dxil") and digest(original) != hashes["now/"+original.name]:
            raise RuntimeError("Native build changed during snapshot. Repeat after it finishes.")
    if digest(native/"LastTrainBelow.exe") != hashes["LastTrainBelow.exe"]:
        raise RuntimeError("Native executable changed during snapshot.")
    save(WORK/"snapshot.json", {"sha256": hashes, "different_shader_files": changed})
    print("Frozen two shader sets. Only these shaders differ:", ", ".join(changed), flush=True)


def capture(api, samples, selected):
    RAW.mkdir(exist_ok=True, parents=True)
    stamp = WORK/"snapshot.json"
    if identifiers() != json.loads(stamp.read_text(encoding="utf8"))["sha256"]:
        raise RuntimeError("Inputs changed since the snapshot")
    for run in RUNS:
        if selected and run.name not in selected:
            continue
        raw = RAW/(run.name+".rgba16f")
        meta = RAW/(run.name+".json")
        info = {
            "snapshot": digest(stamp), "sample_count": samples, "api": api,
            "fps": FPS, "width": WIDTH, "height": HEIGHT, "shutter": 144, **asdict(run),
        }
        if raw.is_file() and meta.is_file():
            prev = json.loads(meta.read_text(encoding="utf8"))
            if prev.get("capture") == info and prev.get("sha256") == digest(raw):
                print("Reusing verified plate", run.name, flush=True)
                continue
        partial = raw.with_suffix(".partial")
        cmd = [WORK/"LastTrainBelow.exe", "--api", api, "--shaders", WORK/run.variant,
               "--assets", WORK/"assets", "--film", "--strict-oit", "--mute", "--validation",
               "--width", str(WIDTH), "--height", str(HEIGHT), "--fps", str(FPS),
               "--samples", str(samples), "--shutter", "144", "--start", str(run.start),
               "--frames", str(run.frames), "--capture-source", "scene", "--capture", partial]
        if run.control:
            cmd.append(run.control)
        print("Rendering", info, flush=True)
        subprocess.run(cmd, check=True)
        if partial.stat().st_size != run.frames * BYTES:
            raise RuntimeError(f"Incomplete capture: {run.name}")
        partial.replace(raw)
        save(meta, {"capture": info, "sha256": digest(raw)})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot", action="store_true")
    p.add_argument("--capture", action="store_true")
    p.add_argument("--native", type=Path, default=ROOT/"build/native")
    p.add_argument("--shaderc", type=Path, default=ROOT/"build/shaderc/release/below-shaderc.exe")
    p.add_argument("--dxc", default=shutil.which("dxc"))
    p.add_argument("--api", choices=("dx12", "vulkan"), default="dx12")
    p.add_argument("--samples", type=int, default=8)
    p.add_argument("--only", nargs="+", choices=[r.name for r in RUNS])
    args = p.parse_args()
    if not args.snapshot and not args.capture:
        p.error("Select --snapshot, --capture or both")
    if args.snapshot:
        if not args.dxc:
            p.error("Supply --dxc or put DXC on PATH")
        snapshot(args.native, args.shaderc, args.dxc)
    if args.capture:
        capture(args.api, args.samples, args.only)


if __name__ == "__main__":
    main()
