# SPDX-License-Identifier: MIT
"""CPU-only tests for complete frames held across a protective capture stop."""
from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from film_test import Fake, film
from film_capture import digest, load_record, save
from film_retain import FrameStore, GIB


class Input(Fake):
    """Use the existing colour chart as a complete scene-linear input stream."""
    reason = "Long GPU wait during paced capture"
    status = "GPU wait 2203.1 ms at submission 51734"
    short_read = 0
    stop = None
    release_at = None
    available = 60 * GIB

    def __init__(self, folder, **overrides):
        super().__init__(folder, samples=[512] * 3, replan=True)
        self.folder.mkdir(exist_ok=True)
        self.parts.mkdir(exist_ok=True)
        self.api = "dx12"
        self.capture_duty = 54
        self.capture_gaps = self.share_gpu = True
        for name, value in overrides.items():
            setattr(self, name, value)

    def rendered_frames(self, start, count, identity, target):
        cmd = self.renderer_cmd(start, count)
        data = subprocess.run(cmd, stdout=subprocess.PIPE, check=True).stdout
        size = len(target)
        if len(data) != count * size:
            raise ValueError("bad synthetic image length")
        with self.renderer_log(start) as fd:
            for i in range(start, start + count):
                if i == self.release_at:
                    self.available = GIB
                fd.write(f"Capture frame {i}, 512 samples, duty 54%\n".encode())
                if i == self.stop:
                    fd.write(f"{self.status}\nStopped at sample 238, completed wait 6002.08 ms\n"
                             f"Last Train Below: {self.reason}\n".encode())
                    fd.flush()
                    raise EOFError(f"frame {i} is missing {size - self.short_read} bytes")
                part = (i - start) * size
                target[:] = data[part:part + size]
                fd.write(f"Exposure {i} GPU 15.83 ms, wall 19.01 ms, wait 1.0 ms\n".encode())
                fd.flush()
                yield i


class Guarded(FrameStore, Input):
    def room(self):
        return self.available


class RetentionTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name).resolve()
        self.key = ""

    def capture(self, label="test", *, cls=Guarded, start=0, **options):
        self.job = cls(self.root / label, **options)
        self.job.recover_id = self.key
        with redirect_stdout(io.StringIO()):
            self.job.expose(start, 21, self.job.identity())
            return self.job.checked(start, 21, self.job.identity(), True)

    def interrupt(self, stop=11, start=0):
        folder = self.root / "test/safety"
        before = set(folder.glob("*.json"))
        with self.assertRaises(EOFError):
            self.capture(stop=stop, start=start)
        receipt, = set(folder.glob("*.json")) - before
        self.key = receipt.stem
        self.assertFalse(self.job.path(start).exists())
        self.assertFalse(self.job.path(start).with_suffix(".json").exists())
        return receipt

    def rejects(self, **kwargs):
        with self.assertRaises((RuntimeError, ValueError)):
            self.capture(**kwargs)
        self.assertFalse(self.job.starts)

    def same(self, a, b):
        self.assertEqual(digest(a["source"]), digest(b["source"]))
        for field in ("pixelsSha256", "frames", "levels", "sampleCount"):
            self.assertEqual(a[field], b[field], field)

    def test_no_unnecessary_writes(self):
        self.same(self.capture("regular", cls=Input), self.capture())
        self.assertFalse((self.root / "test/safety").exists())

    def test_clean_stop_resume(self):
        baseline = self.capture("regular", cls=Input)
        self.interrupt()
        self.same(baseline, self.capture())
        self.assertEqual(self.job.starts, [11])

    def test_nonzero_start_and_second_stop(self):
        baseline = self.capture("regular", cls=Input, start=21)
        self.interrupt(stop=24, start=21)
        self.interrupt(stop=39, start=21)
        self.assertEqual(self.job.starts, [24])
        self.same(baseline, self.capture(start=21))
        self.assertEqual(self.job.starts, [39])

    def test_discard(self):
        for i, options in enumerate((
                dict(reason="Device lost during GPU submission"),
                dict(status="GPU wait 12.0 ms at submission 17"),
                dict(available=GIB), dict(release_at=3), dict(short_read=1),
                dict(stop=0))):
            with self.subTest(options=options):
                with self.assertRaises(EOFError):
                    self.capture(str(i), **{"stop": 5, **options})
                self.assertFalse((self.root / str(i) / "safety").exists())

    def test_corrupt_raw(self):
        raw = self.interrupt().with_suffix(".raw")
        with raw.open("r+b") as f:
            f.seek(73)
            x = f.read(1)[0]
            f.seek(73)
            f.write(bytes([x ^ 1]))
        self.rejects()

    def test_changed_samples(self):
        receipt = self.interrupt()
        meta = load_record(receipt)
        meta["source"]["samples"][0] = 1024
        save(receipt, {**meta, "recordSha256": digest(meta)})
        self.rejects()

    def test_edited_diagnostic(self):
        record = load_record(self.interrupt())
        with (self.root / "test/diagnostics" / record["diagnostic"]).open("ab") as fd:
            fd.write(b"X")
        self.rejects()

    def test_wrong_section(self):
        self.interrupt()
        self.rejects(start=21)

    def test_bad_checksum(self):
        receipt = self.interrupt()
        text = receipt.read_text("utf-8").replace("RGBA16F-LE", "RGBA16F-BE")
        receipt.write_text(text, "utf-8")
        self.rejects()

    def test_reject_under_pressure(self):
        self.interrupt()
        self.rejects(available=GIB)

    def test_cli_rejects_unscoped_recovery(self):
        base = ["film.py", "checkpoints", "--output", str(self.root), "--api", "dx12",
                "--capture-gaps", "--share-gpu", "--capture-duty", "64", "--chunk-seconds", "1",
                "--replan-unfinished", "--section-samples", ",".join(["512"] * 72)]
        prefix = ["--resume-prefix", "000000-" + "a" * 32]
        keep = ["--retain-frames"]
        for extra in (prefix, keep + prefix, keep + prefix + ["--sections", "0", "1"],
                      keep + prefix + ["--sections", "2"], keep + ["--chunk-seconds", "4"],
                      keep + ["--resume-prefix", "../a", "--sections", "0"]):
            with self.subTest(extra=extra), patch.object(sys, "argv", base + extra):
                with self.assertRaises(SystemExit) as error, redirect_stderr(io.StringIO()):
                    film.main()
                self.assertEqual(error.exception.code, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
