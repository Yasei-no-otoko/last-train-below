#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Opt-in Windows integration checks for the staged player's live-only overlay."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile


def check_stage(stage: Path, work: Path, api_validation: bool) -> None:
    app = stage / "LastTrainBelow.exe"
    atlas = stage / "assets/hud.bin"
    if atlas.read_bytes() != Path(__file__).with_name("hud.bin").read_bytes():
        raise RuntimeError("The package does not contain the current HUD atlas.")
    assets = work / "external assets"
    shutil.copytree(stage / "assets", assets, ignore=shutil.ignore_patterns("hud.bin"))
    external = ["--assets", str(assets)]
    width, height = 321, 181

    def run(api, *flags, missing=False):
        command = [
            app,
            "--api",
            api,
            "--width",
            str(width),
            "--height",
            str(height),
            "--frames",
            "1",
            "--mute",
            "--validation",
            *flags,
        ]
        if api_validation:
            command.append("--api-validation")
        result = subprocess.run(
            command, capture_output=True, cwd=work, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW
        )
        if missing:
            if result.returncode and b"assets/hud.bin" in result.stderr and b"--no-hud" in result.stderr:
                return None
            raise RuntimeError("Expected an actionable missing-atlas diagnostic.")
        if result.returncode or b"[NRI error]" in result.stderr:
            raise RuntimeError(result.stderr.decode(errors="replace"))
        return result.stdout

    run("dx12", "--hidden", *external, missing=True)
    run("dx12", "--hidden", "--no-hud", *external)
    run("vulkan", "--hidden", "--film", *external)
    report = work / "trace.json"
    data = run(
        "dx12",
        "--benchmark",
        str(report),
        "--profile",
        "--capture-source",
        "present",
        "--capture",
        "-",
        *external,
    )
    passes = json.loads(report.read_bytes())["passes"]
    if (
        len(data) != width * height * 8
        or passes[-1] != "blitVS/blitPS"
        or any("nativeHudPS" in s for s in passes)
    ):
        raise RuntimeError("The headless presentation path changed.")

    (assets / "hud.bin").write_bytes(b"short")
    run("vulkan", "--hidden", *external, missing=True)
    shutil.copyfile(atlas, assets / "hud.bin")
    run("dx12", "--hidden", "--hold")
    run("vulkan", "--hidden", "--hold", *external)
    print("Overlay checks passed with packaged, external, missing and truncated atlases.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", required=True, type=Path, help="Staged Windows player directory")
    parser.add_argument("--api-validation", action="store_true", help="Also require platform debug layers")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="train-hud-") as folder:
        check_stage(args.package.resolve(strict=True), Path(folder), args.api_validation)
