#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Check a staged Windows release and, optionally, its benchmark evidence. No GPU launch."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
from struct import error as StructError, unpack_from
import sys
import wave

ROOT = Path(__file__).resolve().parents[1]
EXE = "LastTrainBelow.exe"
VERSION = "1.0.0"
ICONS = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
ASSETS = {
    "hud.bin": 1280 * 512,
    "rail.bin": 2048 * 1024 * 4,
    "ao-bent.bin": 256 * 256 * 2,
    "ao-occluder.bin": 24 * 384 * 2,
}
SOUNDS = ("station", "open", "hold", "release", "home", "board", "prelude")
LICENSES = (
    "NRI.txt",
    "vma.txt",
    "d3d12ma.txt",
    "d3d12ma-NOTICES.txt",
    "Vulkan-Headers/LICENSE.md",
    "Vulkan-Headers/LICENSES/MIT.txt",
    "Vulkan-Headers/LICENSES/Apache-2.0.txt",
    "barlow-OFL.txt",
    "barlowcondensed-OFL.txt",
)


def check(condition, message: str) -> None:
    if not condition:
        raise ValueError(message)


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


class WindowsPlayer:
    """Inspect the linked x64 image, including its actual resource directory."""

    def __init__(self, image: bytes):
        self.image = image
        pe = unpack_from("<I", image, 60)[0]
        check(image[:2] == b"MZ" and image[pe : pe + 4] == b"PE\0\0", "Invalid Windows executable.")
        cpu, count = unpack_from("<HH", image, pe + 4)
        opt_size, flags, magic = unpack_from("<HHH", image, pe + 20)
        check(cpu == 0x8664 and magic == 0x20B and not (flags & 0x2000), "Expected x64 EXE.")
        table = pe + 24 + opt_size
        self.sections = [unpack_from("<III", image, table + i * 40 + 12) for i in range(count)]
        imports, _, resources, _ = unpack_from("<IIII", image, pe + 24 + 112 + 8)
        self.base = self.locate(resources)
        current = self.locate(imports)
        self.libraries = []
        while True:
            name = unpack_from("<I", image, current + 12)[0]
            if not name:
                break
            start = self.locate(name)
            self.libraries.append(image[start : image.index(b"\0", start)].decode("ascii").lower())
            current += 20
        check({"kernel32.dll", "dxgi.dll", "d3d12.dll"} <= set(self.libraries), "Unexpected imports.")
        for name in self.libraries:
            check(
                not name.startswith(("msvcr", "msvcp", "vcruntime", "ucrtbase", "api-ms-win-crt")),
                f"Dynamic MSVC runtime dependency {name}. Use -Standalone.",
            )

    def locate(self, address: int) -> int:
        for start, count, offset in self.sections:
            if start <= address < start + count:
                return offset + address - start
        raise ValueError("An executable section is missing.")

    def resource(self, kind: int, key: int) -> bytes:
        node = self.base
        for wanted in (kind, key, None):
            named, numeric = unpack_from("<HH", self.image, node + 12)
            for i in range(named + numeric):
                ident, target = unpack_from("<II", self.image, node + 16 + 8 * i)
                if wanted is None or wanted == ident:
                    check(bool(target & (1 << 31)) == (wanted is not None), "Invalid resource tree.")
                    node = self.base + (target & 0x7FFFFFFF)
                    break
            else:
                raise ValueError(f"Missing Windows resource {kind}/{key}.")
        rva, size = unpack_from("<II", self.image, node)
        pos = self.locate(rva)
        check(pos + size <= len(self.image), "Truncated resource.")
        return self.image[pos : pos + size]

    def verify(self) -> dict:
        version = self.resource(16, 1)
        strings = {
            "CompanyName": "Yasei-no-otoko",
            "ProductName": "Last Train Below",
            "FileVersion": VERSION,
            "ProductVersion": VERSION,
            "OriginalFilename": EXE,
        }
        for key, value in strings.items():
            needle = (key + "\0").encode("utf-16le")
            start = (version.index(needle) + len(needle) + 3) & ~3
            check(
                version.startswith((value + "\0").encode("utf-16le"), start),
                f"Unexpected Windows version field {key}.",
            )
        group = self.resource(14, 1)
        check(unpack_from("<HHH", group) == (0, 1, len(ICONS)), "Unexpected icon group.")
        images = {}
        for i in range(len(ICONS)):
            w, h, _, _, planes, depth, size, rid = unpack_from("<BBBBHHIH", group, 6 + 14 * i)
            side = w or 256
            png = self.resource(3, rid)
            check(
                w == h
                and (planes, depth) == (1, 32)
                and len(png) == size
                and png.startswith(b"\x89PNG\r\n\x1a\n")
                and unpack_from(">II", png, 16) == (side, side),
                f"Invalid {side}px Windows icon.",
            )
            images[str(side)] = sha256(png).hexdigest()
        check(tuple(sorted(map(int, images))) == ICONS, "Missing Windows icon sizes.")
        return {"metadata": strings, "icons": images, "imports": sorted(self.libraries)}


def verify_shader(folder: Path, name: str) -> None:
    # DXIL container chunks and SPIR-V instructions are length-delimited.
    dx = (folder / f"{name}.dxil").read_bytes()
    size, count = unpack_from("<II", dx, 24)
    check(dx.startswith(b"DXBC") and size == len(dx) and 0 < count <= 128, f"Bad DXIL container {name}.")
    dx_stage = None
    for i in range(count):
        pos = unpack_from("<I", dx, 32 + 4 * i)[0]
        chunk, length = unpack_from("<4sI", dx, pos)
        check(pos + 8 + length <= size, f"Truncated DXIL chunk in {name}.")
        if chunk == b"DXIL":
            dx_stage = unpack_from("<I", dx, pos + 8)[0] >> 16
    spv = (folder / f"{name}.spv").read_bytes()
    check(len(spv) % 4 == 0 and spv.startswith(b"\x03\x02\x23\x07"), f"Bad SPIR-V header {name}.")
    pos = 20
    spv_stage = None
    while pos < len(spv):
        op, words = unpack_from("<HH", spv, pos)
        end = pos + words * 4
        check(words > 0 and end <= len(spv), f"Truncated SPIR-V in {name}.")
        if op == 15 and spv[pos + 12 : end].split(b"\0", 1)[0].decode() == name:
            spv_stage = unpack_from("<I", spv, pos + 4)[0]
        pos = end
    stages = (1, 0) if name.endswith("VS") else (0, 4) if name.endswith("PS") else (5, 5)
    check((dx_stage, spv_stage) == stages, f"Shader stage or entry point mismatch in {name}.")


def verify_evidence(folder: Path, stage: Path, preference: str | None) -> dict:
    # Reuse the benchmark's pure validation and scoring functions only.
    api = runpy.run_path(str(ROOT / "tools/compare-gpu.py"))
    manifest = api["load"](folder / "manifest.json")
    key = manifest["fingerprint"]
    cfg = manifest["configuration"]
    check(sha256(api["canonical"](cfg)).hexdigest() == key, "Invalid benchmark fingerprint.")
    check(
        api["runtime_inputs"](stage / EXE) == cfg["inputs"],
        "Player, shaders, assets or comparison script differ from benchmark inputs.",
    )
    orders = [
        ["dx12", "vulkan"] if i % 2 == 0 else ["vulkan", "dx12"] for i in range(1 if cfg["smoke"] else 5)
    ]
    check(cfg["pairs"] == orders, "Incomplete or unexpected benchmark schedule.")
    rows = []
    for index, order in enumerate(orders, 1):
        marker = api["load"](folder / f"pair-{index:02}.done.json")
        check(
            marker["fingerprint"] == key
            and marker["order"] == order
            and re.fullmatch(f"pair-{index:02}-[0-9a-f]{{12}}", marker["folder"]),
            f"Incompatible marker for pair {index}.",
        )
        trial = folder / marker["folder"]
        names = [
            name + suffix for name in order for suffix in (".json", ".monitor.json", ".command.json", ".log")
        ]
        check(
            trial.resolve().parent == folder and marker["files"] == {n: digest(trial / n) for n in names},
            f"Evidence changed in pair {index}.",
        )
        for name in order:
            row = api["verify_run"](trial, name, cfg)
            row.update(pair=index, evidence=f"{trial.name}/{name}.json")
            rows.append(row)
    summary = api["summarize"](rows, cfg, key)
    check(summary == api["load"](folder / "summary.json"), "Benchmark summary differs from raw measurements.")
    decision = summary["decision"]
    if decision["fasterApi"]:
        check(preference == decision["fasterApi"], "preferred-api.txt differs from the measured result.")
    return {"fingerprint": key, "smoke": cfg["smoke"], "light": cfg["light"], "decision": decision}


def verify(stage: Path, benchmark: Path | None, release: bool) -> dict:
    metadata = WindowsPlayer((stage / EXE).read_bytes()).verify()
    pipeline = json.loads((ROOT / "web/pipeline.json").read_bytes())
    entries = {"OitInsertPS"} | {
        entry for shader in pipeline.values() if not shader.get("webOnly") for entry in shader["entry"]
    }
    files = {EXE, "PLAYER.md", "THIRD_PARTY.md", "assets/ao-license.txt"}
    files.update(f"licenses/{item}" for item in LICENSES)
    files.update(f"assets/{name}" for name in ASSETS)
    files.update(f"assets/audio/{stem}.wav" for stem in SOUNDS)
    files.update(f"shaders/{name}.{ext}" for name in entries for ext in ("dxil", "spv"))
    for name in ("LICENSE", "LICENSE.md", "LICENSE.txt", "NOTICE", "NOTICE.md", "NOTICE.txt"):
        if (ROOT / name).is_file() or (stage / name).is_file():
            files.add(name)
    preference = None
    if (stage / "preferred-api.txt").is_file():
        files.add("preferred-api.txt")
        preference = (stage / "preferred-api.txt").read_text(encoding="ascii").strip()
        check(preference in ("dx12", "vulkan"), "Invalid preferred-api.txt.")
    if release:
        check(any(name.startswith("LICENSE") for name in files), "The release needs a root license.")
        check(preference, "The release needs a preferred-api.txt.")
        check(benchmark, "Supply --benchmark with the full comparison directory.")
    actual = set()
    for path in stage.rglob("*"):
        check(
            not path.is_symlink() and path.resolve().is_relative_to(stage),
            f"Unexpected link in package {path.name}.",
        )
        if path.is_file():
            actual.add(path.relative_to(stage).as_posix())
            check(path.stat().st_size, f"Empty file {path.name}.")
    check(
        files == actual, f"Missing files {sorted(files - actual)}. Unexpected files {sorted(actual - files)}."
    )
    for name in sorted(entries):
        verify_shader(stage / "shaders", name)
    for name, length in ASSETS.items():
        check((stage / "assets" / name).stat().st_size == length, f"Incorrect texture size for {name}.")
    audio = {}
    for name in SOUNDS:
        with wave.open(str(stage / f"assets/audio/{name}.wav"), "rb") as pcm:
            check(
                (pcm.getnchannels(), pcm.getsampwidth(), pcm.getframerate()) == (2, 2, 24000),
                f"Wrong PCM format in {name}.",
            )
            count = pcm.getnframes()
            check(count and len(pcm.readframes(count)) == count * 4, f"Truncated PCM in {name}.")
            audio[name] = count / 24000
    check(audio["prelude"] == 34 and audio["home"] == 38, "Film stems must span 34 + 38 seconds.")
    check(audio["board"] == 2.92, "The split-flap recording must span 2.92 seconds.")
    hashes = {name: digest(stage / name) for name in sorted(files)}
    for name in files:
        if name == "PLAYER.md":
            source = ROOT / "native" / name
        elif name == "assets/hud.bin":
            source = ROOT / "native/hud.bin"
        elif name.startswith("assets/"):
            source = ROOT / "web" / name
        elif name == "THIRD_PARTY.md" or name.startswith(("NOTICE", "LICENSE")):
            source = ROOT / name
        else:
            continue
        if source.is_file():
            check(hashes[name] == digest(source), f"Packaged {name} differs from the repository.")
    evidence = verify_evidence(benchmark, stage, preference) if benchmark else None
    if release:
        check(
            not evidence["smoke"] and not evidence["light"],
            "The Windows release decision requires the full-quality comparison.",
        )
    return {
        "fileCount": len(files),
        "bytes": sum((stage / name).stat().st_size for name in files),
        "sha256": hashes,
        "windows": metadata,
        "audioSeconds": audio,
        "shaderPairs": len(entries),
        "preferredApi": preference,
        "benchmark": evidence,
        "releaseChecks": release,
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--package", type=Path, required=True, help="Directory staged by tools/build-native.ps1")
    p.add_argument("--benchmark", type=Path, help="Verify measured runtime inputs and recompute the ranking")
    p.add_argument("--release", action="store_true", help="Check the 4K release choice and license")
    p.add_argument("--out", type=Path, help="New verification JSON outside the staged package")
    args = p.parse_args()
    stage = args.package.resolve(strict=True)
    bench = args.benchmark.resolve(strict=True) if args.benchmark else None
    result = verify(stage, bench, args.release)
    if args.out:
        check(not args.out.resolve().is_relative_to(stage), "--out must be outside the package.")
        with args.out.open("x", encoding="utf-8", newline="\n") as f:
            json.dump(result, f, ensure_ascii=False, allow_nan=False, indent=2)
            f.write("\n")
    print(
        f"Verified {result['fileCount']} files, {result['shaderPairs']} shader pairs, {len(ICONS)} icon sizes."
    )
    print(f"{EXE} SHA-256 {result['sha256'][EXE]}")
    if result["benchmark"]:
        mode = "smoke" if result["benchmark"]["smoke"] else "light" if result["benchmark"]["light"] else "4K"
        print(f"Matched {mode} evidence. {json.dumps(result['benchmark']['decision'])}")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, StructError, wave.Error, EOFError, KeyError, TypeError) as exc:
        print(f"Package verification failed. {exc}", file=sys.stderr)
        sys.exit(1)
