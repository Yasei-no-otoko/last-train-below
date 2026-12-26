"""Bounded-memory capture and lossless, independently verifiable checkpoints."""

from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from uuid import uuid4

import av
import numpy as np

import film_color
import film_denoise
from film_audit import require, sha256

ROOT = Path(__file__).resolve().parents[1]
FPS = 60
EDL = ((0, 2), (11, 14), (19, 21), (31, 36), (40, 44), (51, 55), (64, 68))
GBR_PQ = ["-color_primaries", "bt2020", "-color_trc", "smpte2084",
          "-colorspace", "rgb", "-color_range", "pc"]


@dataclass(frozen=True)
class Spec:
    width: int = 3840
    height: int = 2160
    frames: int = 72 * FPS
    chunk: int = 4 * FPS
    cuts: tuple = tuple((a * FPS, b * FPS) for a, b in EDL)

    @property
    def cut_frames(self):
        return sum((end - start) // 2 for start, end in self.cuts)

    def sections(self):
        for start in range(0, self.frames, self.chunk):
            yield start, min(self.chunk, self.frames - start)


def commit(temp, path, preserve=False):
    if not preserve:
        os.replace(temp, path)
    elif os.name == "nt":
        # rename on Windows refuses to replace an existing destination.
        os.rename(temp, path)
    else:
        os.link(temp, path)
        temp.unlink()


def save(path, data, *, preserve=False):
    temp = path.with_suffix(f".{uuid4().hex}.partial.json" if preserve else ".partial.json")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8")
    commit(temp, path, preserve)


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def load_record(path, *, legacy=False):
    data = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(data, dict), f"invalid record {path.name}")
    # Legacy levels and export reports predate the final schedule and checksum.
    if legacy and not {"sectionSamples", "sourceHashes", "recordHashes", "recordSha256"} & data.keys():
        return data
    checksum = data.pop("recordSha256", None)
    require(digest(data) == checksum, f"damaged record {path.name}")
    return data


def valid_hash(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def light_levels(rows):
    levels = {}
    for name, field in (("MaxCLL", "maxRGB"), ("MaxFALL", "meanMaxRGB"), ("maxMeanY", "meanY")):
        brightest = max(rows, key=lambda f: f[field])
        levels[name] = math.ceil(brightest[field] - 1e-6)
        levels[name + "Frame"] = brightest["frame"]
    return levels


@contextmanager
def pipe(cmd, **streams):
    """Propagate either side of a broken pipeline and reap only our own children."""
    with subprocess.Popen(cmd, **streams) as child:
        try:
            yield child
            if child.stdin is not None:
                child.stdin.close()
            if child.wait():
                raise subprocess.CalledProcessError(child.returncode, cmd)
        finally:
            if child.poll() is None:
                child.kill()


def read_into(source, target, frame):
    view = memoryview(target).cast("B")
    while view:
        n = source.readinto(view)
        if not n:
            raise EOFError(f"frame {frame} is missing {len(view)} bytes")
        view = view[n:]


def validate_samples(samples, spec):
    if isinstance(samples, (list, tuple)):
        require(len(samples) == math.ceil(spec.frames / spec.chunk),
                "supply one sample count per section")
        values = samples
    else:
        values = (samples,)
    require(all(type(n) is int and 1 <= n <= 4096 and (n & (n - 1)) == 0 for n in values),
            "use power-of-two sample counts from 1 through 4096")


def schedule(samples, spec):
    validate_samples(samples, spec)
    return [samples for _ in spec.sections()] if type(samples) is int else list(samples)


class Capture:
    def __init__(self, ffmpeg, folder, renderer, api, samples, threads, spec=Spec(),
                 *, replan=False, capture_duty=0, share_gpu=False, capture_gaps=False):
        self.ffmpeg, self.folder, self.renderer = ffmpeg, folder, renderer
        require(type(capture_duty) is int and 0 <= capture_duty < 100,
                "use a whole GPU duty percentage between 1 and 99, or 0 to disable pacing")
        # Only the interval between GPU jobs changes. It is safe to resume
        # with a different duty using the same binary and sample schedule.
        self.capture_duty = capture_duty
        self.share_gpu = share_gpu
        self.capture_gaps = capture_gaps
        # Unspecified settings have capture defaults. Transferred encodes can
        # instead discover a single consistent API and plan from the records.
        self.expect_api, self.expect_samples = api is not None, samples is not None
        self.replan = replan
        require(not replan or isinstance(samples, (list, tuple)),
                "--replan-unfinished requires a complete --section-samples plan")
        api = api or "dx12"
        samples = 8 if samples is None else samples
        validate_samples(samples, spec)
        if capture_gaps:
            require(share_gpu and api == "dx12", "--capture-gaps requires --share-gpu and DX12")
        if share_gpu:
            require(capture_duty and min(schedule(samples, spec)) > 1,
                    "--share-gpu requires --capture-duty and two or more samples per frame")
        if isinstance(samples, list):
            samples = tuple(samples)
        self.api, self.samples, self.threads, self.spec = api, samples, threads, spec
        self.parts = folder / "checkpoints"
        self.command = [ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-xerror", "-y"]

    def identity(self):
        renderer = self.renderer
        shaders = renderer.parent / "shaders"
        # Match the launcher's installed and in-tree layouts. Sound, poster,
        # fallback MP4, UI sprites and WebAssembly never enter a scene capture.
        assets = renderer.parent / "assets"
        if not assets.is_dir():
            assets = renderer.parent / "../../web/assets"
        files = {renderer.name: sha256(renderer),
                 "film_denoise.py": sha256(Path(film_denoise.__file__)),
                 "film_color.py": sha256(Path(film_color.__file__))}
        for name in ("rail.bin", "ao-occluder.bin", "ao-bent.bin"):
            files["assets/" + name] = sha256(assets / name)
        for f in sorted(shaders.rglob("*")):
            if f.is_file() and f.suffix.lower() in (".spv", ".dxil"):
                files["shaders/" + f.relative_to(shaders).as_posix()] = sha256(f)
        require(any(k.startswith("shaders/") for k in files), "no compiled shaders")
        samples = list(self.samples) if isinstance(self.samples, tuple) else self.samples
        result = dict(schema=2, files=files, api=self.api, samples=samples,
                      width=self.spec.width, height=self.spec.height, fps=FPS,
                      frames=self.spec.frames, chunk=self.spec.chunk, format="gbrp12le-PQ2020")
        if self.share_gpu:
            result["filmTargets"] = "shared-v1"
        return result

    def renderer_cmd(self, start, count):
        s = self.spec
        samples = self.samples
        if isinstance(samples, tuple):
            index = start // s.chunk
            require(start + count <= (index + 1) * s.chunk, "capture crosses sample sections")
            samples = samples[index]
        return [self.renderer, "--api", self.api, "--width", str(s.width),
                "--height", str(s.height), "--film", "--start", str(start),
                "--frames", str(count), "--samples", str(samples), "--capture", "-",
                *(["--capture-duty", str(self.capture_duty)] if self.capture_duty else []),
                *(["--share-gpu"] if self.share_gpu else []),
                *(["--capture-gaps"] if self.capture_gaps else [])]

    def ffv1_cmd(self, path):
        s = self.spec
        slices = 24 if s.height >= 720 else 4
        return [*self.command, "-f", "rawvideo", "-pixel_format", "gbrp12le",
                "-video_size", f"{s.width}x{s.height}", "-framerate", str(FPS),
                *GBR_PQ, "-i", "pipe:0", "-an", "-c:v", "ffv1", "-level", "3",
                "-g", "1", "-slicecrc", "1", "-coder", "1", "-slices", str(slices),
                "-threads", str(min(slices, self.threads)), "-pix_fmt", "gbrp12le",
                *GBR_PQ, "-fps_mode", "passthrough", path]

    def pixel_hash(self, path, count):
        """Verify one complete section. No temporary file holds decoded pixels."""
        s = self.spec
        with av.open(str(path), mode="r") as media:
            require(len(media.streams) == len(media.streams.video) == 1, "expected a single video")
            stream = media.streams.video[0]
            c = stream.codec_context
            require(c.codec.name == "ffv1" and c.format is not None and c.format.name == "gbrp12le", "wrong FFV1 format")
            require((c.width, c.height) == (s.width, s.height) and stream.average_rate == FPS,
                    "wrong FFV1 dimensions or frame rate")
            require((c.color_primaries, c.color_trc, c.colorspace, c.color_range) == (9, 16, 0, 2),
                    "wrong FFV1 colour metadata")
            # Demux only. Matroska millisecond rounding costs at most 0.03 frames.
            seen = 0
            for packet in media.demux(stream):
                if not packet.size:
                    continue
                require(seen < count and packet.is_keyframe and not packet.is_corrupt,
                        f"unexpected or damaged FFV1 packet {seen}")
                require(packet.pts is not None and abs(packet.pts * stream.time_base * FPS - seen) <= .031,
                        f"irregular FFV1 timestamp at local frame {seen}")
                seen += 1
            require(seen == count, f"expected {count} FFV1 packets, got {seen}")
        cmd = [*self.command, "-filter_threads", "1", "-err_detect", "crccheck+explode",
               "-threads", str(self.threads), "-thread_type", "slice", "-thread_queue_size", "1",
               "-i", path, "-map", "0:v:0",
               "-noautoscale", "-c:v", "rawvideo", "-threads:v", "1", "-pix_fmt", "+gbrp12le",
               "-fps_mode", "passthrough", "-thread_queue_size", "1", "-f", "rawvideo", "pipe:1"]
        left = s.width * s.height * 6 * count
        pixels = hashlib.sha256()
        buf = memoryview(bytearray(1 << 20))
        # FFV1 slice CRC failures can be logged at error level without a failing
        # process exit code. self.command already specifies -v error and -xerror.
        with tempfile.TemporaryFile() as errors:
            with pipe(cmd, stdout=subprocess.PIPE, stderr=errors, bufsize=0) as decoder:
                while n := decoder.stdout.readinto(buf):
                    left -= n
                    require(left >= 0, "unexpected extra FFV1 pixels")
                    pixels.update(buf[:n])
            errors.seek(0)
            message = errors.read(2048)
            require(not message, f"FFV1 decoder error: {message.decode(errors='replace')}")
        require(left == 0, f"FFV1 stream missing {left} decoded bytes")
        return pixels.hexdigest()

    def path(self, start):
        return self.parts / f"{start:06d}.mkv"

    def present(self):
        # A section from a different timeline can start between two of our
        # boundaries. Never silently skip its receipt, even in a sparse set.
        starts = set()
        if self.parts.is_dir():
            names = {self.path(start).stem for start, _ in self.spec.sections()}
            for path in self.parts.iterdir():
                if path.suffix.lower() in (".mkv", ".json") and path.stem.isdecimal():
                    require(path.stem in names, f"unexpected checkpoint boundary {path.name}")
                    starts.add(int(path.stem))
        return starts

    def validate_source(self, source, index, expected=None):
        """Only the schedule entries for other sections may differ."""
        s = self.spec
        if expected is not None:
            # Compare every field, including future settings and all file hashes.
            compare = {**source, "samples": expected["samples"]} if self.replan else source
            if digest(compare) != digest(expected):
                raise RuntimeError(f"changed source in section {index}. Use another --output directory")
        required = dict(schema=2, format="gbrp12le-PQ2020", width=s.width, height=s.height,
                        fps=FPS, frames=s.frames, chunk=s.chunk)
        require(digest({k: source[k] for k in required}) == digest(required),
                "wrong checkpoint schema, dimensions, format or timing")
        files = source["files"]
        require(isinstance(files, dict) and files and all(valid_hash(v) for v in files.values()),
                "invalid capture file hashes")
        require(source["api"] in ("dx12", "vulkan") and
                (not self.expect_api or self.api == source["api"]), "wrong capture API")
        actual = schedule(source["samples"], s)[index]
        if self.replan:
            if actual != self.samples[index]:
                raise RuntimeError(f"section {index} already has {actual} samples, "
                                   f"requested {self.samples[index]}")
        elif self.expect_samples and digest(self.samples) != digest(source["samples"]):
            raise RuntimeError(f"changed source sample plan in section {index}")
        return actual

    def checked(self, start, count, expected=None, deep=False):
        """A matching byte hash authenticates the stream previously decoded in full."""
        path = self.path(start)
        data = load_record(path.with_suffix(".json"))
        actual = self.validate_source(data["source"], start // self.spec.chunk, expected)
        # Schema 2 initially stored the count only in the complete source plan.
        if "sampleCount" in data and digest(data["sampleCount"]) != digest(actual):
            raise RuntimeError(f"conflicting recorded sample count at frame {start}")
        require(digest([r["frame"] for r in data["frames"]]) == digest(list(range(start, start + count))),
                f"bad frame sequence at {start}")
        require(valid_hash(data["pixelsSha256"]) and data["levels"] == light_levels(data["frames"]),
                f"bad pixel hash or light levels at {start}")
        require(path.stat().st_size == data["bytes"] and sha256(path) == data["sha256"],
                f"damaged checkpoint at {start}")
        if deep:
            require(self.pixel_hash(path, count) == data["pixelsSha256"], f"pixel mismatch at {start}")
        return data

    def renderer_log(self, start):
        if not self.capture_duty:
            return tempfile.TemporaryFile()
        folder = self.folder / "diagnostics"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{start:06d}.{uuid4().hex}.log"
        stream = path.open("x+b")
        print(f"live log: diagnostics/{path.name}", flush=True)
        return stream

    def rendered_frames(self, start, count, identity, target):
        """Yield complete fixed-time exposures. No history feeds an offline frame."""
        i, end, restarts = start, start + count, 0
        timeout = b"Last Train Below: GPU did not reach the completion fence"
        while i < end:
            cmd = self.renderer_cmd(i, end - i)
            # A driver can print more than a pipe's capacity before the first
            # image. Capture diagnostics separately so stdout stays binary.
            retry = False
            with self.renderer_log(i) as log:
                try:
                    with pipe(cmd, stdout=subprocess.PIPE, stderr=log) as renderer:
                        while i < end:
                            try:
                                read_into(renderer.stdout, target, i)
                            except EOFError:
                                status = renderer.wait(timeout=10)
                                log.seek(max(0, log.seek(0, os.SEEK_END) - 8192))
                                tail = log.read().rstrip()
                                if (self.capture_duty or status != 1 or restarts >= 2 or
                                        tail.splitlines()[-1:] != [timeout] or
                                        any(s in tail.lower() for s in
                                            (b"device lost", b"device_lost", b"device_removed",
                                             b"device_hung", b"device_reset"))):
                                    raise
                                require(self.identity() == identity,
                                        "renderer or assets changed before retry")
                                restarts += 1
                                retry = True
                                print(f"fence timeout, recapturing frame {i} "
                                      f"(restart {restarts}/2)", flush=True)
                                break
                            yield i
                            i += 1
                        else:
                            require(not renderer.stdout.read(1), "renderer emitted trailing bytes")
                except subprocess.CalledProcessError as error:
                    # The exact timeout above is the only failed exit we accept.
                    if not retry or error.returncode != 1:
                        raise
                finally:
                    limit = (256 << 10) if self.capture_duty else 8192
                    log.seek(max(0, log.seek(0, os.SEEK_END) - limit))
                    diagnostic = log.read().decode("utf-8", errors="replace").rstrip()
                    if diagnostic:
                        print(diagnostic, flush=True)

    def expose(self, start, count, identity):
        s = self.spec
        destination = self.path(start)
        temp = destination.with_suffix(f".{uuid4().hex}.partial.mkv" if self.replan else ".partial.mkv")
        # Even an uncompressible four-second chunk must fit without filling the disk.
        required = s.width * s.height * 6 * count + min(2 << 30, s.width * s.height * 256)
        require(shutil.disk_usage(self.parts).free > required, "low disk space for next checkpoint")
        source = bytearray(s.width * s.height * 8)
        dst = np.empty((3, s.height, s.width), dtype="<u2")
        pixels = memoryview(dst).cast("B")
        raw_sha = hashlib.sha256()
        rows = []
        t0 = time.monotonic()
        with pipe(self.ffv1_cmd(temp), stdin=subprocess.PIPE) as writer:
            with closing(self.rendered_frames(start, count, identity, source)) as frames:
                for i in frames:
                    stats = film_color.grade(source, dst)
                    rows.append({"frame": i, **stats})
                    raw_sha.update(pixels)
                    writer.stdin.write(pixels)
                    if (i + 1 - start) % FPS == 0:
                        print(f"captured {i+1}/{s.frames} in {time.monotonic()-t0:.1f}s this section",
                              flush=True)
        require(self.identity() == identity, "renderer or assets changed while capturing")
        require(self.pixel_hash(temp, count) == raw_sha.hexdigest(), "FFV1 lossless round trip failed")
        data = dict(source=identity, sha256=sha256(temp), pixelsSha256=raw_sha.hexdigest(),
                    sampleCount=schedule(identity["samples"], s)[start // s.chunk],
                    bytes=temp.stat().st_size, frames=rows, levels=light_levels(rows))
        if self.replan:
            require(not os.path.lexists(destination.with_suffix(".json")),
                    f"checkpoint record appeared while capturing {start}")
        commit(temp, destination, self.replan)
        save(destination.with_suffix(".json"), {**data, "recordSha256": digest(data)},
             preserve=self.replan)
        print(f"verified {start}..{start+count-1} | {data['bytes']/1e6:.2f} MB | "
              f"{time.monotonic()-t0:.1f}s | {data['levels']}", flush=True)
        return data

    def checkpoints(self, only=None, *, deep=False):
        self.parts.mkdir(parents=True, exist_ok=True)
        source = self.identity()
        targets = list(self.spec.sections())
        if only is not None:
            require(only and set(only) <= set(range(len(targets))), "section index out of range")
        # Preflight even the sections outside --sections before publishing any
        # new work. Never repair or replace existing files during a replan.
        present = self.present()
        todo = []
        for i, (start, count) in enumerate(targets):
            reason = "new"
            if start in present:
                try:
                    self.checked(start, count, source, deep)
                except (FileNotFoundError, KeyError, ValueError, TypeError) as ex:
                    if self.replan:
                        raise ValueError(f"cannot replan damaged or incomplete section {i}") from ex
                    reason = str(ex)
                else:
                    print(f"reusing verified section {i} from frame {start}", flush=True)
                    continue
            if only is None or i in only:
                todo.append((i, start, count, reason))
        for i, start, count, reason in todo:
            print(f"capturing section {i} from frame {start} ({reason})", flush=True)
            self.expose(start, count, source)

    def validate_manifest(self, records):
        """Validate either the freshly collected set or a transferred summary."""
        source = records["source"]
        self.validate_source(source, 0)
        actual = schedule(source["samples"], self.spec)
        require(schedule(records["sectionSamples"], self.spec) == actual and
                isinstance(records["sectionSamples"], list), "wrong final section samples")
        if self.replan:
            require(actual == list(self.samples), "wrong final section samples")
        for key in ("hashes", "sourceHashes", "recordHashes"):
            hashes = records[key]
            require(isinstance(hashes, list) and len(hashes) == len(actual)
                    and all(valid_hash(h) for h in hashes), f"invalid {key}")
        if not self.replan:
            require(all(h == digest(source) for h in records["sourceHashes"]),
                    "mixed capture plans require --replan-unfinished and --section-samples")

    def collect(self, deep=False, *, verify=False):
        # Allow encoding a transferred set without the renderer installed.
        self.present()
        source, rows, hashes = None, [], []
        samples, sources, receipts = [], [], []
        for i, (start, count) in enumerate(self.spec.sections()):
            data = self.checked(start, count, source, deep)
            source = source or data["source"]
            samples.append(schedule(data["source"]["samples"], self.spec)[i])
            sources.append(digest(data["source"]))
            receipts.append(digest(data))
            rows.extend(data["frames"])
            hashes.append(data["sha256"])
        if len(set(sources)) > 1:
            source = {**source, "samples": samples}
        result = dict(source=source, levels=light_levels(rows), hashes=hashes,
                      sectionSamples=samples, sourceHashes=sources, recordHashes=receipts)
        self.validate_manifest(result)
        summary = {**result, "frames": rows}
        path = self.folder / "levels.json"
        if not verify:
            save(path, {**summary, "recordSha256": digest(summary)})
        elif path.exists():
            previous = load_record(path, legacy=not self.replan)
            fields = summary if "sectionSamples" in previous else {
                k: summary[k] for k in ("source", "levels", "hashes", "frames")}
            require(digest(previous) == digest(fields), "levels.json does not match checkpoints")
        return result

    def verification_records(self, deep=False):
        """Prefer originals. A transferred video can still carry its summary."""
        if deep or self.present():
            return self.collect(deep, verify=True)
        path = self.folder / "levels.json"
        if not path.exists():
            require(not self.expect_samples, "verification of a sample plan requires levels.json or checkpoints")
            return None
        summary = load_record(path, legacy=not self.replan)
        frames = summary.pop("frames")
        require(digest([r["frame"] for r in frames]) == digest(list(range(self.spec.frames))) and
                digest(summary["levels"]) == digest(light_levels(frames)), "inconsistent levels.json")
        if "sectionSamples" in summary:
            self.validate_manifest(summary)
        else:
            self.validate_source(summary["source"], 0)
        return summary
