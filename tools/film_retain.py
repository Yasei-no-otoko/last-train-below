# SPDX-License-Identifier: MIT
"""Keep whole scene-linear exposures in RAM for a one-second capture.

Only a completed long fence wait can produce a recovery pair. All other
failures discard the cached data. This module never restarts the renderer.
"""
from contextlib import closing
import hashlib
import os
from pathlib import Path
import re
import shutil
from uuid import uuid4

from film_capture import Capture, digest, load_record, require, save, schedule, sha256

GIB = 1 << 30
FORMAT = "RGBA16F-LE-pregrade"


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def clear_stop(log, first, missing, n):
    """Match the ordered exposure log, then the explicit protective exit."""
    text = log.read_text(encoding="utf8", errors="replace").strip()
    if re.search(r"device[ _-](lost|hung|removed|reset)|failure|error|timeout|did not reach",
                 text, re.I):
        return False
    starts = [(int(a), int(b)) for a, b in re.findall(
        r"^Capture frame (\d+), (\d+) samples, duty ", text, re.M)]
    done = [int(i) for i in re.findall(r"^Exposure (\d+) GPU ", text, re.M)]
    if starts != [(i, n) for i in range(first, missing + 1)] or done != list(range(first, missing)):
        return False
    ending = re.search(
        r"^GPU wait ([0-9]+(?:\.[0-9]+)?) ms at submission \d+\s+"
        r"Stopped at sample (\d+), completed wait [0-9.]+ ms\s+"
        r"Last Train Below: Long GPU wait during paced capture\Z", text, re.M)
    return bool(ending and float(ending[1]) >= 1500 and int(ending[2]) <= n)


class FrameStore:
    """Mixin for the native capture and its CPU stand-in."""
    recover_id = ""
    last_diag = None

    def renderer_log(self, start):
        fd = super().renderer_log(start)
        self.last_diag = Path(fd.name) if isinstance(fd.name, str) else None
        return fd

    def room(self):
        import psutil
        return psutil.virtual_memory().available

    def keep(self, start, count, identity, saved, first, diag):
        size = self.spec.width * self.spec.height * 8
        require(0 < len(saved) < count and self.identity() == identity, "changed source")
        folder = self.folder / "safety"
        require(not folder.is_symlink() and folder.resolve() == folder, "unexpected folder")
        folder.mkdir(exist_ok=True)
        require(shutil.disk_usage(folder).free > size * len(saved) + 12 * GIB,
                "low recovery space")
        key = f"{start:06d}-" + uuid4().hex
        path = folder / (key + ".raw")
        hashes = []
        with path.open("xb") as out:
            for i, (idx, data, mark) in enumerate(saved):
                require(idx == start + i and len(data) == size and mark == sha(data),
                        "in-memory frame changed")
                require(out.write(data) == size, "short write")
                hashes.append(mark)
            out.flush()
            os.fsync(out.fileno())
        info = dict(format=FORMAT, source=identity, start=start, count=count, size=size,
                    complete=len(saved), raw=sha256(path), hashes=hashes, first=first,
                    diagnostic=diag.name, diagnosticHash=sha256(diag))
        save(path.with_suffix(".json"), {**info, "recordSha256": digest(info)}, preserve=True)
        print("Stored complete frames for separate review:", key, len(saved), flush=True)

    def recover(self, start, count, identity):
        """Verify every cached input before launching the remaining exposures."""
        key = self.recover_id
        require(re.fullmatch(r"[0-9]{6}-[a-f0-9]{32}", key) and
                key.startswith(f"{start:06d}-"), "wrong recovery ID")
        path = self.folder / "safety" / (key + ".raw")
        receipt = path.with_suffix(".json")
        require(path.resolve() == path and receipt.resolve() == receipt, "unexpected path")
        info = load_record(receipt)
        size = self.spec.width * self.spec.height * 8
        n = info["complete"]
        require(info["format"] == FORMAT and info["start"] == start and
                info["count"] == count and info["size"] == size, "wrong format")
        require(digest(info["source"]) == digest(identity) and self.identity() == identity,
                "changed renderer, assets or exposure plan")
        require(type(n) is int and 0 < n < count and n == len(info["hashes"]) and
                n * size == path.stat().st_size, "wrong prefix size")
        require(sha256(path) == info["raw"], "damaged raw prefix")
        log = info["diagnostic"]
        first = info["first"]
        require(type(first) is int and start <= first < start + n and
                re.fullmatch(r"[0-9]{6}\.[a-f0-9]{32}\.log", log) and
                log.startswith(f"{first:06d}."), "unknown diagnostic")
        diag = self.folder / "diagnostics" / log
        samples = schedule(identity["samples"], self.spec)[start // self.spec.chunk]
        require(diag.resolve() == diag and sha256(diag) == info["diagnosticHash"] and
                clear_stop(diag, first, start + n, samples), "unconfirmed safety stop")
        require(self.room() > n * size + 18 * GIB, "low available RAM for recovery")
        result = []
        with path.open("rb") as src:
            for i, mark in enumerate(info["hashes"]):
                data = src.read(size)
                require(len(data) == size and sha(data) == mark, "frame hash")
                result.append((start + i, data, mark))
            require(not src.read(1), "trailing source")
        return result

    def rendered_frames(self, start, count, identity, target):
        size = self.spec.width * self.spec.height * 8
        require(len(target) == size and count <= 60 and start % self.spec.chunk == 0,
                "unexpected exposure layout")
        require(self.capture_duty and self.share_gpu and self.capture_gaps and
                self.replan and self.api == "dx12", "requires guarded capture")
        saved = []
        if self.recover_id:
            saved = self.recover(start, count, identity)
            print("Replaying verified complete frames", len(saved), "from", start, flush=True)
            for i, data, mark in saved:
                require(mark == sha(data), "corrupt restored frame")
                target[:] = data
                yield i
            del data
            self.recover_id = ""
        first = start + len(saved)
        limit = start + count
        samples = schedule(identity["samples"], self.spec)[start // self.spec.chunk]
        keep = self.room() > (limit - first) * size + 18 * GIB
        if not keep:
            print("Low host memory. Continuing without a cache.", flush=True)
            saved.clear()
        with closing(super().rendered_frames(first, limit - first, identity, target)) as stream:
            for expected in range(first, limit):
                try:
                    i = next(stream)
                except EOFError as exc:
                    # Stop even on successful retention. Only trust complete
                    # earlier images when the very next frame had zero bytes.
                    try:
                        if (keep and expected > first and len(saved) == expected - start and
                                str(exc) == f"frame {expected} is missing {size} bytes" and
                                self.last_diag and clear_stop(self.last_diag, first, expected, samples)):
                            self.keep(start, count, identity, saved, first, self.last_diag)
                    except Exception as error:
                        print("Could not retain source prefix:", error, flush=True)
                    raise
                require(i == expected, "renderer order")
                if keep and i + 1 < limit:
                    try:
                        if self.room() < 16 * GIB:
                            raise MemoryError
                        # Grading can reuse the readback buffer. Copy it first.
                        src = bytes(target)
                        saved.append((i, src, sha(src)))
                        del src
                    except MemoryError:
                        keep = False
                        saved.clear()
                        print("Low host memory. Released the cache.", flush=True)
                yield i
            sentinel = object()
            require(next(stream, sentinel) is sentinel, "too many renderer frames")
        saved.clear()


class PrefixCapture(FrameStore, Capture):
    pass
