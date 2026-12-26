#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Run paired, reproducible Windows benchmarks of Last Train Below. Python 3.10+."""

from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
from statistics import fmean, median
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
APIS = ("dx12", "vulkan")
MIB = 1024**2
GIB = 1024**3
SCHEMA = 1


class Failure(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise Failure(message)


def now_us() -> int:
    return time.time_ns() // 1000


def utc(us: int) -> str:
    return datetime.fromtimestamp(us / 1e6, timezone.utc).isoformat(timespec="milliseconds")


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_text(path: Path, text: str) -> None:
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    with temp.open("x", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def save(path: Path, value) -> None:
    write_text(path, json.dumps(value, allow_nan=False, sort_keys=True, indent=2) + "\n")


def load(path: Path):
    def reject(token):
        raise Failure(f"Invalid numeric value {token} in {path.name}")

    return json.loads(path.read_bytes(), parse_constant=reject)


@contextmanager
def lock_output(out: Path):
    import msvcrt

    require(
        not out.is_relative_to(ROOT)
        and not any((folder / ".git").exists() for folder in (out, *out.parents)),
        "Choose --out outside a Git checkout.",
    )
    out.mkdir(exist_ok=True, parents=True)
    with (out / ".benchmark.lock").open("a+b") as f:
        if not f.tell():
            f.write(b"0")
            f.flush()
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise Failure(f"Another run owns {out}") from exc
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def runtime_inputs(exe: Path) -> dict[str, str]:
    folder = exe.parent
    assets = folder / "assets"
    if not assets.is_dir():
        assets = folder.parent.parent / "web" / "assets"
    shaders = folder / "shaders"
    require(
        exe.is_file() and shaders.is_dir() and assets.is_dir(),
        "Expected the staged player with sibling shaders and assets.",
    )
    dxil = {p.stem for p in shaders.glob("*.dxil")}
    spirv = {p.stem for p in shaders.glob("*.spv")}
    required = {"OitInsertPS", "waterCS", "worldPS", "temporalCS", "displayCS", "blitPS"}
    require(required <= dxil and dxil == spirv, "Expected matching DXIL and SPIR-V shader sets.")
    files = {exe.name: exe, "tools/compare-gpu.py": Path(__file__)}
    files.update({path.name: path for path in folder.glob("*.dll")})
    for folder in (assets, shaders):
        for path in folder.rglob("*"):
            if not path.is_file():
                continue
            if folder == shaders and path.suffix not in (".dxil", ".spv"):
                continue
            files[f"{folder.name}/{path.relative_to(folder).as_posix()}"] = path
    return {key: digest(path) for key, path in sorted(files.items())}


def probe(exe: Path, api: str, adapter: str) -> dict:
    p = subprocess.run(
        [exe, "--probe", "--api", api],
        cwd=exe.parent,
        timeout=60,
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    require(p.returncode == 0, f"{api} probe failed. {p.stderr.decode(errors='replace')[-400:]}")
    result = json.loads(p.stdout)
    require(
        result["api"] == api and result["gpu"].casefold() == adapter.casefold(),
        f"Requested {adapter} on {api}, got {result.get('gpu')} on {result.get('api')}",
    )
    uid = result["deviceUid"]
    require(re.fullmatch(r"[0-9a-fA-F]{32}", uid) and int(uid, 16), "Missing adapter UID.")
    require(
        result["orderedViews"] is True and result["timestampHz"] > 0,
        f"{api} lacks interlock or timestamp support.",
    )
    return result


def configuration(args) -> dict:
    probes = {api: probe(args.exe, api, args.adapter) for api in APIS}
    for key in ("gpu", "deviceUid", "deviceId", "nriVersion"):
        require(probes["dx12"][key] == probes["vulkan"][key], f"Probe mismatch in {key}.")
    width, height = (1920, 1080) if args.light else (3840, 2160)
    if args.smoke:
        width, height = 640, 360
    pairs = 1 if args.smoke else 5
    return {
        "schema": SCHEMA,
        "inputs": runtime_inputs(args.exe),
        "os": list(sys.getwindowsversion()[:3]),
        "python": list(sys.version_info[:3]),
        "probes": probes,
        "smoke": args.smoke,
        "light": args.light,
        "width": width,
        "height": height,
        "start": 0,
        "frames": 32 if args.smoke else 4320,
        "warmup": 4 if args.smoke else 60,
        "timelineFps": 60,
        "pairs": [list(APIS if i % 2 == 0 else reversed(APIS)) for i in range(pairs)],
        "settleSeconds": args.settle if args.settle is not None else (0 if args.smoke else 3),
        "sampleSeconds": 0.05 if args.smoke else 0.5,
        "monitor": not args.no_monitor,
        "targetFps": 60 if args.light else 30,
    }


def manifest(out: Path, config: dict, resume: bool) -> str:
    key = hashlib.sha256(canonical(config)).hexdigest()
    path = out / "manifest.json"
    if path.exists():
        require(resume, "This output already has a manifest. Use --resume or a new directory.")
        old = load(path)
        require(
            old["fingerprint"] == key and canonical(old["configuration"]) == canonical(config),
            "Fingerprint mismatch. Preserve this evidence and start in a fresh --out.",
        )
    else:
        require(
            not any(p.name != ".benchmark.lock" for p in out.iterdir()),
            "Use an empty output directory or resume a valid manifest.",
        )
        save(path, {"createdUtc": utc(now_us()), "configuration": config, "fingerprint": key})
    return key


class Pdh:
    """Windows performance counters, sampled outside the player with no elevation."""

    def __init__(self) -> None:
        import ctypes as ct

        self.ct = ct
        api = ct.WinDLL("pdh.dll")
        dword = ct.c_uint32
        handle = ct.c_void_p
        ptr = ct.POINTER
        string = ct.c_wchar_p

        class Value(ct.Structure):
            _fields_ = [("status", dword), ("number", ct.c_double)]

        class Item(ct.Structure):
            _fields_ = [("name", string), ("value", Value)]

        self.item = Item
        self.query = handle()
        self.counters = {}
        self.errors = {}
        for name, types in {
            "PdhOpenQueryW": [string, ct.c_size_t, ptr(handle)],
            "PdhAddEnglishCounterW": [handle, string, ct.c_size_t, ptr(handle)],
            "PdhCollectQueryData": [handle],
            "PdhGetFormattedCounterArrayW": [handle, dword, ptr(dword), ptr(dword), handle],
            "PdhCloseQuery": [handle],
        }.items():
            func = getattr(api, name)
            func.argtypes = types
            func.restype = dword
        self.api = api
        status = api.PdhOpenQueryW(None, 0, ct.byref(self.query))
        if status:
            raise OSError(f"PdhOpenQuery 0x{status:08x}")
        for key, spec in [
            ("engine", r"\GPU Engine(*)\Utilization Percentage"),
            ("memory", r"\GPU Adapter Memory(*)\Dedicated Usage"),
        ]:
            counter = handle()
            status = api.PdhAddEnglishCounterW(self.query, spec, 0, ct.byref(counter))
            if status:
                self.errors[key] = f"add counter 0x{status:08x}"
            else:
                self.counters[key] = counter

    def close(self) -> None:
        if self.query:
            self.api.PdhCloseQuery(self.query)
            self.query = None

    def collect(self) -> None:
        status = self.api.PdhCollectQueryData(self.query)
        if status:
            self.errors["query"] = f"collect 0x{status:08x}"

    def values(self, key: str) -> list[tuple[str, float]]:
        if key not in self.counters:
            return []
        ct = self.ct
        size = ct.c_uint32()
        count = ct.c_uint32()
        read = self.api.PdhGetFormattedCounterArrayW
        for _ in range(4):
            buf = ct.create_string_buffer(size.value) if size.value else None
            status = read(self.counters[key], 0x8200, ct.byref(size), ct.byref(count), buf)
            if status == 0x800007D2 and 0 < size.value < 64 * 1024 * 1024:
                continue  # PDH_MORE_DATA, including a new process joining mid-query
            if status or not buf or count.value * ct.sizeof(self.item) > ct.sizeof(buf):
                break
            data = ct.cast(buf, ct.POINTER(self.item))
            return [
                (v.name, v.value.number)
                for v in data[: count.value]
                if v.name and v.value.status in (0, 1) and math.isfinite(v.value.number)
            ]
        self.errors[key] = f"read counter 0x{status:08x}"
        return []


def sample(pdh: Pdh, uid: str, pid: int, start_us: int) -> dict:
    pdh.collect()
    end_us = now_us()
    value = int(uid, 16)
    match_id = f"luid_0x{value >> 32:08x}_0x{value & 0xFFFFFFFF:08x}_phys_0"
    others = defaultdict(float)
    player = defaultdict(float)
    for name, usage in pdh.values("engine"):
        name = name.lower()
        if match_id not in name:
            continue
        m = re.fullmatch(r"pid_(\d+)_.+_eng_(\d+)_engtype_.+", name)
        if not m:
            continue
        grouped = player if int(m[1]) == pid else others
        grouped[m[2]] += max(0.0, usage)
    memory = next((int(n) for name, n in pdh.values("memory") if name.lower() == match_id), None)
    # Retain aggregate load only. No process names, IDs or command lines enter the evidence.
    return {
        "fromUs": start_us,
        "toUs": end_us,
        "externalBusiestPct": round(min(100, max(others.values(), default=0)), 3) if player else None,
        "playerBusiestPct": round(min(100, max(player.values())), 3) if player else None,
        "adapterDedicatedBytes": memory,
    }


def monitor(cmd: list, log: Path, config: dict, api: str, timeout: float) -> dict:
    result = {"launchedUs": now_us(), "errors": {}, "samples": []}
    pdh = None
    if config["monitor"]:
        try:
            pdh = Pdh()
            pdh.collect()
        except OSError as exc:
            result["errors"]["startup"] = str(exc)
    interval = config["sampleSeconds"]
    last = now_us()
    uid = config["probes"][api]["deviceUid"]
    try:
        with (
            log.open("xb") as f,
            subprocess.Popen(
                cmd,
                cwd=cmd[0].parent,
                stdout=f,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            ) as player,
        ):
            deadline = time.monotonic() + timeout
            try:
                while True:
                    remain = deadline - time.monotonic()
                    if remain <= 0:
                        raise Failure(f"{api} timed out after {timeout:g} seconds. See {log}.")
                    try:
                        player.wait(timeout=min(interval, remain) if pdh else remain)
                        break
                    except subprocess.TimeoutExpired:
                        if pdh:
                            point = sample(pdh, uid, player.pid, last)
                            result["samples"].append(point)
                            last = point["toUs"]
                require(player.returncode == 0, f"{api} exited {player.returncode}. See {log}.")
            except BaseException:
                if player.poll() is None:
                    player.terminate()
                raise
    finally:
        if pdh:
            result["errors"].update(pdh.errors)
            pdh.close()
    result["exitedUs"] = now_us()
    return result


def quantile(values: list, quantile_pct: int):
    ordered = sorted(values)
    return ordered[math.ceil(len(values) * quantile_pct / 100) - 1]


def stats(values: list[float]) -> dict:
    return {
        "meanMs": fmean(values),
        "p50Ms": quantile(values, 50),
        "p95Ms": quantile(values, 95),
        "p99Ms": quantile(values, 99),
        "maxMs": max(values),
        "fps": 1000 / fmean(values),
    }


def assess_load(raw: dict, os_data: dict, config: dict) -> dict:
    start = raw["startUnixUs"]
    end = start + int(raw["measuredSpanMs"] * 1000)
    require(
        os_data["launchedUs"] <= start < end <= os_data["exitedUs"] + 10000,
        "Player and sampler clocks disagree.",
    )
    windows = [s for s in os_data["samples"] if start <= s["fromUs"] < s["toUs"] <= end]
    engine = [s for s in windows if s["externalBusiestPct"] is not None]
    ext = [s["externalBusiestPct"] for s in engine]
    dedicated = [s["adapterDedicatedBytes"] for s in windows if s["adapterDedicatedBytes"] is not None]
    coverage = sum(s["toUs"] - s["fromUs"] for s in engine) / (end - start)
    busy = sum(value >= 10 for value in ext)
    peak = max(dedicated, default=None)
    flags = []
    if not config["monitor"]:
        flags.append("monitor disabled")
    elif coverage < 0.8:
        flags.append("limited engine coverage")
    if config["monitor"] and not dedicated:
        flags.append("adapter VRAM unavailable")
    if busy >= 2 and busy >= len(ext) * 0.1:
        flags.append("external GPU activity")
    if peak is not None and raw["videoMemoryBytes"] and peak >= raw["videoMemoryBytes"] * 0.90:
        flags.append("adapter VRAM above 90%")
    rows = raw["measurements"]
    if any(r["vramBudgetBytes"] and r["vramBytes"] >= r["vramBudgetBytes"] * 0.90 for r in rows):
        flags.append("player near OS memory budget")
    if any(r["vramBytes"] is None for r in rows):
        flags.append("missing player VRAM")
    return {
        "coverage": coverage,
        "samples": len(ext),
        "busySamples": busy,
        "flags": flags,
        "externalP95Pct": quantile(ext, 95) if ext else None,
        "externalPeakPct": max(ext, default=None),
        "adapterPeakDedicatedBytes": peak,
    }


def verify_run(folder: Path, api: str, config: dict) -> dict:
    raw = load(folder / f"{api}.json")
    os_data = load(folder / f"{api}.monitor.json")
    require(b"[NRI error]" not in (folder / f"{api}.log").read_bytes(), f"{api} reports an NRI error.")
    expected = dict(config["probes"][api])
    for name in ("width", "height", "start", "frames", "warmup", "timelineFps", "light"):
        expected[name] = config[name]
    expected.update(
        film=True,
        offline=False,
        samples=1,
        hdr=False,
        profile=False,
        validation=False,
        apiValidation=False,
        validationErrors=0,
        controls=0,
        holding=False,
        mouse=[0, 0],
        deferredOit=True,
    )
    for name, value in expected.items():
        match = raw.get(name) is value if type(value) is bool else raw.get(name) == value
        require(match, f"{api} {name} mismatch. Expected {value!r}, got {raw.get(name)!r}.")
    rows = raw["measurements"]
    require(len(rows) == expected["frames"], f"{api} has missing frames.")
    elapsed = 0
    usage, budgets = [], []
    for i, r in enumerate(rows):
        error = f"{api} inconsistent measurement at frame {i}."
        require(r["frame"] == expected["start"] + i, error)
        for key in ("gpuMs", "wallMs", "updateMs", "waitMs", "elapsedMs"):
            require(math.isfinite(r[key]) and r[key] >= 0, error)
        require(
            r["wallMs"] > 0
            and r["gpuMs"] > 0
            and r["updateMs"] + r["waitMs"] <= r["wallMs"] + 0.001
            and r["elapsedMs"] - elapsed >= r["wallMs"] - 0.001,
            error,
        )
        elapsed = r["elapsedMs"]
        layers, over, rounds = r["maxLayers"], r["overflowPixels"], r["iterations"]
        pages, multi = r["oitPages"], r["multiLayerPixels"]
        pixels = raw["width"] * raw["height"]
        slots = min(pixels, max(1024, (pixels + 31) // 32))
        require(
            layers >= 0
            and 0 <= over <= multi <= pixels
            and pages == max(1, (multi + slots - 1) // slots)
            and (over > 0) == (rounds > pages)
            and pages <= rounds <= pages * max(1, (layers + 7) // 8)
            and r["submissions"] == rounds,
            error,
        )
        require((r["vramBytes"] is None) == (r["vramBudgetBytes"] is None), error)
        if r["vramBytes"] is not None:
            require(r["vramBytes"] >= 0 and r["vramBudgetBytes"] >= 0, error)
            usage.append(r["vramBytes"])
            budgets.append(r["vramBudgetBytes"])
    require(elapsed == raw["measuredSpanMs"], "Measured span mismatch.")
    require(
        raw["vram"]["samples"] == len(usage)
        and raw["vram"]["peakUsageBytes"] == max(usage, default=None)
        and raw["vram"]["minBudgetBytes"] == min(budgets, default=None),
        "VRAM summary mismatch.",
    )
    oit = {
        "maxIterations": max(r["iterations"] for r in rows),
        "peakLayers": max(r["maxLayers"] for r in rows),
        "peakOverflowPixels": max(r["overflowPixels"] for r in rows),
    }
    require(
        raw["oit"] == oit and oit["peakLayers"] > 0,
        f"{api} OIT counters disagree or no transparent geometry was measured.",
    )
    oit["replayedFrames"] = sum(r["iterations"] > 1 for r in rows)
    oit["overflowPixelsSum"] = sum(r["overflowPixels"] for r in rows)
    result = {
        "api": api,
        "startUtc": utc(raw["startUnixUs"]),
        "spanMs": elapsed,
        "wallBudgetMisses": sum(r["wallMs"] > 1000 / config["targetFps"] for r in rows),
        "peakVramBytes": max(usage, default=None),
        "minBudgetBytes": min(budgets, default=None),
        "oit": oit,
        "load": assess_load(raw, os_data, config),
    }
    for key, label in (("wallMs", "wallTime"), ("gpuMs", "gpuTime")):
        computed = stats([r[key] for r in rows])
        for stat, value in computed.items():
            require(
                math.isclose(raw[label][stat], value, rel_tol=1e-5, abs_tol=0.000002),
                f"{api} {label} {stat} disagrees with frame records.",
            )
        result[label] = computed
    return result


def launch(args, folder: Path, api: str, config: dict) -> dict:
    require(runtime_inputs(args.exe) == config["inputs"], "Runtime inputs changed before launch.")
    cmd = [args.exe, "--api", api, "--film"]
    for name in ("width", "height", "start", "frames", "warmup"):
        cmd.extend([f"--{name}", str(config[name])])
    cmd.extend(["--fps", str(config["timelineFps"]), "--benchmark", folder / f"{api}.json"])
    if config["light"]:
        cmd.append("--light")
    save(folder / f"{api}.command.json", [str(p) if not isinstance(p, Path) else p.name for p in cmd])
    if config["settleSeconds"]:
        time.sleep(config["settleSeconds"])
    print(f"  {utc(now_us())}  {api}  {config['frames']} frames", flush=True)
    os_data = monitor(cmd, folder / f"{api}.log", config, api, args.timeout)
    save(folder / f"{api}.monitor.json", os_data)
    require(runtime_inputs(args.exe) == config["inputs"], "Runtime inputs changed during launch.")
    row = verify_run(folder, api, config)
    print(
        f"    wall {row['wallTime']['meanMs']:.3f} ms  GPU {row['gpuTime']['meanMs']:.3f} ms"
        f"  p99 wall {row['wallTime']['p99Ms']:.3f} ms  {', '.join(row['load']['flags'])}",
        flush=True,
    )
    return row


def run_pair(args, config: dict, key: str, index: int, order: list[str]) -> list[dict]:
    stamp = args.out / f"pair-{index:02}.done.json"
    names = [api + suffix for api in order for suffix in (".json", ".monitor.json", ".command.json", ".log")]
    print(f"Pair {index}/{len(config['pairs'])}  {' then '.join(order)}", flush=True)
    if stamp.exists():
        marker = load(stamp)
        require(
            marker["fingerprint"] == key
            and marker["order"] == order
            and re.fullmatch(f"pair-{index:02}-[0-9a-f]{{12}}", marker["folder"]),
            f"Incompatible commit marker {stamp.name}.",
        )
        folder = args.out / marker["folder"]
        require(
            folder.resolve().parent == args.out and marker["files"] == {n: digest(folder / n) for n in names},
            f"Evidence for pair {index} changed. Start a new run in a fresh directory.",
        )
        rows = [verify_run(folder, api, config) for api in order]
        print("  Verified complete pair. Reusing both runs.", flush=True)
    else:
        # Never combine one old run with one new run after an interruption.
        folder = args.out / f"pair-{index:02}-{uuid.uuid4().hex[:12]}"
        folder.mkdir()
        rows = [launch(args, folder, api, config) for api in order]
        save(
            stamp,
            {
                "fingerprint": key,
                "order": order,
                "folder": folder.name,
                "files": {n: digest(folder / n) for n in names},
            },
        )
    for row in rows:
        row["pair"] = index
        row["evidence"] = f"{folder.name}/{row['api']}.json"
    return rows


def summarize(rows: list[dict], config: dict, key: str) -> dict:
    groups = {}
    for api in APIS:
        selected = [r for r in rows if r["api"] == api]
        timing = {
            kind: {k: median(r[kind][k] for r in selected) for k in selected[0][kind]}
            for kind in ("gpuTime", "wallTime")
        }
        wall = timing["wallTime"]
        budget = 1000 / config["targetFps"]
        groups[api] = {
            **timing,
            "sustainsTarget": None if config["smoke"] else wall["meanMs"] <= budget,
            "p99WithinBudget": None if config["smoke"] else wall["p99Ms"] <= budget,
            "gatePassed": None if config["smoke"] else (wall["meanMs"] <= budget and wall["p99Ms"] <= budget),
            "peakVramBytes": max(
                (r["peakVramBytes"] for r in selected if r["peakVramBytes"] is not None), default=None
            ),
            "peakLayers": max(r["oit"]["peakLayers"] for r in selected),
            "replayedFrames": sum(r["oit"]["replayedFrames"] for r in selected),
            "flaggedRuns": sum(bool(r["load"]["flags"]) for r in selected),
        }
    means = [groups[a]["wallTime"]["meanMs"] for a in APIS]
    gap = 100 * (max(means) - min(means)) / min(means)
    metric = "p99Ms" if gap <= 2.0 + 1e-10 else "meanMs"
    values = [groups[a]["wallTime"][metric] for a in APIS]
    chosen = None if config["smoke"] or values[0] == values[1] else APIS[values.index(min(values))]
    wins = {api: 0 for api in APIS}
    for i in range(0, len(rows), 2):
        first, second = sorted(rows[i : i + 2], key=lambda r: r["wallTime"]["meanMs"])
        if first["wallTime"]["meanMs"] < second["wallTime"]["meanMs"]:
            wins[first["api"]] += 1
    decision = {
        "meanWallGapPct": gap,
        "metric": metric,
        "fasterApi": chosen,
        "gatePassed": groups[chosen]["gatePassed"] if chosen else None,
        "reviewLoad": any(row["load"]["flags"] for row in rows),
        "pairMeanWins": wins,
    }
    return {"schema": SCHEMA, "fingerprint": key, "summary": groups, "decision": decision, "runs": rows}


def fmt(value, scale=1, places=1) -> str:
    return "n/a" if value is None else f"{value / scale:.{places}f}"


def markdown(data: dict, config: dict) -> str:
    decision = data["decision"]
    card = config["probes"]["dx12"]
    gpu = card["gpu"].replace("|", r"\|")
    lines = [
        "# Last Train Below GPU comparison",
        "",
        f"{gpu} on device {card['deviceUid']}. "
        f"{config['width']} × {config['height']} pixels, {'light' if config['light'] else 'full'} quality. "
        f"Each run covers {config['frames']} film frames at 60 Hz after {config['warmup']} warmup frames.",
        "",
    ]
    if config["smoke"]:
        lines += ["**Smoke test only.** These measurements do not select the Windows backend.", ""]
    elif decision["fasterApi"]:
        winner = decision["fasterApi"]
        metric = "p99" if decision["metric"] == "p99Ms" else "mean"
        lines += [
            f"**{winner} ranks first** by median {metric} wall time. "
            f"The two median means differ by {decision['meanWallGapPct']:.2f}%. "
            f"The {config['targetFps']} fps gate {'passed' if decision['gatePassed'] else 'failed'}.",
            "",
        ]
    else:
        lines += ["Both APIs tied after comparing p99 wall times.", ""]
    if decision["reviewLoad"]:
        lines += ["Review the load flags below before interpreting the ranking. All runs were retained.", ""]
    lines += [
        "## Medians across runs",
        "",
        "| API | Wall mean ms | Wall p99 ms | Wall fps | GPU mean ms | GPU p99 ms | Peak MiB | Gate |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for api, agg in data["summary"].items():
        w, g = agg["wallTime"], agg["gpuTime"]
        gate = "n/a" if config["smoke"] else ("pass" if agg["gatePassed"] else "fail")
        lines.append(
            f"| {api} | {w['meanMs']:.3f} | {w['p99Ms']:.3f} | {w['fps']:.2f} | "
            f"{g['meanMs']:.3f} | {g['p99Ms']:.3f} | {fmt(agg['peakVramBytes'], MIB)} | {gate} |"
        )
    lines += [
        "",
        "## Individual runs",
        "",
        "Timing columns list mean, median, p95 and p99 in milliseconds. Follow an API link for raw frame data.",
        "",
        "| Pair | API | UTC start | Wall | GPU | Over budget | Peak MiB | Replayed frames | Max layers |",
        "| ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for row in data["runs"]:

        def timings(kind):
            return " / ".join(f"{row[kind][q]:.3f}" for q in ("meanMs", "p50Ms", "p95Ms", "p99Ms"))

        lines.append(
            f"| {row['pair']} | [{row['api']}]({row['evidence']}) | {row['startUtc']} | "
            f"{timings('wallTime')} | {timings('gpuTime')} | {row['wallBudgetMisses']} | "
            f"{fmt(row['peakVramBytes'], MIB)} | {row['oit']['replayedFrames']} | "
            f"{row['oit']['peakLayers']} |"
        )
    lines += [
        "",
        "## Load during each run",
        "",
        "| Pair | API | External engine p95 % | Coverage % | Adapter peak GiB | Player budget min GiB | Flags |",
        "| ---: | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in data["runs"]:
        load_info = row["load"]
        lines.append(
            f"| {row['pair']} | {row['api']} | {fmt(load_info['externalP95Pct'])} | "
            f"{100 * load_info['coverage']:.1f} | {fmt(load_info['adapterPeakDedicatedBytes'], GIB, 2)} | "
            f"{fmt(row['minBudgetBytes'], GIB, 2)} | {', '.join(load_info['flags']) or 'none'} |"
        )
    lines += [
        "",
        "External engine use is the busiest engine summed over other processes in each sample. "
        "Coverage is the fraction of measured time with attributable engine samples. "
        "A missing observation is shown as n/a.",
        "",
        f"Input fingerprint {data['fingerprint']}",
        "",
    ]
    return "\n".join(lines)


def arguments():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--exe", type=Path, required=True, help="Staged LastTrainBelow.exe")
    p.add_argument("--out", type=Path, required=True, help="Evidence directory outside Git")
    p.add_argument(
        "--adapter", default="AMD Radeon RX 6900 XT", help="Exact expected GPU name, ignoring case"
    )
    p.add_argument("--light", action="store_true", help="1080p light quality and 60 fps gate")
    p.add_argument("--smoke", action="store_true", help="One short pair at 640x360, no ranking")
    p.add_argument("--resume", action="store_true", help="Verify and reuse completed pairs")
    p.add_argument("--no-monitor", action="store_true", help="Disable external PDH observations")
    p.add_argument("--settle", type=float, help="Equal idle interval before each run, in seconds")
    p.add_argument("--timeout", type=float, default=1800, help="Per-process timeout in seconds")
    args = p.parse_args()
    if args.settle is not None and not 0 <= args.settle <= 600:
        p.error("--settle must be in [0, 600]")
    if not 0 < args.timeout <= 86400:
        p.error("--timeout must be in (0, 86400]")
    args.exe = args.exe.resolve(strict=True)
    args.out = args.out.resolve()
    return args


def main():
    args = arguments()
    require(os.name == "nt", "This test requires Windows and the native player.")
    with lock_output(args.out):
        config = configuration(args)
        key = manifest(args.out, config, args.resume)
        rows = []
        for index, order in enumerate(config["pairs"], 1):
            rows.extend(run_pair(args, config, key, index, order))
        data = summarize(rows, config, key)
        save(args.out / "summary.json", data)
        write_text(args.out / "REPORT.md", markdown(data, config))
        print(args.out / "REPORT.md")
        if config["smoke"]:
            print("Smoke validation passed. No backend recommendation.")
        else:
            print(json.dumps(data["decision"], indent=2))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Interrupted. Use --resume to verify and reuse completed pairs.", file=sys.stderr)
        sys.exit(130)
    except (Failure, OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        print(f"Benchmark failed. {exc}", file=sys.stderr)
        sys.exit(1)
