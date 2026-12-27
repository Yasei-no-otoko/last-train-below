"""Small CPU-only end-to-end tests. No game executable or GPU is used."""

import io
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

import numpy as np
import av
import numba

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import film
from film_audit import audit, check_packet_budget, high_tier, read_headers, read_nclx
from film_capture import Capture, Spec, commit, digest, light_levels, load_record, read_into, save
from film_color import HALF, grade, trim_sdr, PQ_NITS
from film_denoise import KERNELS, reconstruct


def synthetic(start, count):
    """A tiny renderer stand-in using the public packed RGBA16F contract."""
    pixels = np.ones((180, 320, 4), dtype="<f2")
    for i, color in enumerate((0, 0.18, 1, 100, (1, 0, 0), (0, 1, 0), (0, 0, 1))):
        pixels[:, i * 40:(i + 1) * 40, :3] = color
    for frame in range(start, start + count):
        pixels[:, 280:, :3] = 0.04 + frame / 80
        pixels[120:, :280, :3] = 0.015
        x = frame * 4
        pixels[136:160, x:x+24, :3] = (4, 2, 0.125)
        sys.stdout.buffer.write(pixels.tobytes())


numba.set_num_threads(min(4, numba.config.NUMBA_NUM_THREADS))
SMALL = Spec(320, 180, 60, 21, ((0, 10), (18, 26), (44, 56)))


class Fake(Capture):
    def __init__(self, folder, samples=1, *, replan=False):
        super().__init__(film.ffmpeg_path(), folder, None, "vulkan", samples, 4, SMALL,
                         replan=replan)
        self.starts = []

    def identity(self):
        return dict(schema=2, format="gbrp12le-PQ2020", files={"fake.exe": digest("synthetic")},
                    api=self.api, samples=self.samples, width=320, height=180,
                    frames=60, fps=60, chunk=21)

    def renderer_cmd(self, start, count):
        self.starts.append(start)
        return [sys.executable, "-B", Path(__file__).resolve(), "synthetic", str(start), str(count)]


def soundtrack(path, samples):
    t = np.arange(samples) / 48000
    pcm = (np.sin(2 * math.pi * 440 * t) * (1 << 19)).astype("<i4")
    packed = pcm.repeat(2).view("u1").reshape(-1, 4)[:, :3].tobytes()
    with wave.open(str(path), "wb") as f:
        f.setparams((2, 3, 48000, 0, "NONE", "NONE"))
        f.writeframes(packed)


class FilmTests(unittest.TestCase):
    def test_high_tier(self):
        fields = dict(general_profile_idc=2, general_tier_flag=1, general_level_idc=153,
                      vui_hrd_parameters_present_flag=1, nal_hrd_parameters_present_flag=1,
                      bit_rate_scale=3, cpb_size_scale=6)
        fields["bit_rate_value_minus1[0]"] = 265624
        fields["cpb_size_value_minus1[0]"] = 46874
        self.assertEqual(high_tier(fields.__getitem__)["bitRate"], 136_000_000)
        for name in ("general_tier_flag", "general_level_idc", "nal_hrd_parameters_present_flag",
                     "bit_rate_scale", "cpb_size_value_minus1[0]"):
            with self.assertRaises(ValueError):
                high_tier({**fields, name: 0}.__getitem__)
        cfg = bytearray(23)
        cfg[0], cfg[1], cfg[12] = 1, 34, 153
        time_base = Fraction(1, 60)
        good = [(i - 2, 250000) for i in range(90)]
        bits = check_packet_budget(cfg, good, time_base, 60)
        self.assertEqual(bits["peakSecondBits"], 120_000_000)
        self.assertEqual(bits["peakDemandBits"], 2_000_000)
        with self.assertRaisesRegex(ValueError, "buffer budget"):
            check_packet_budget(cfg, [(i, 500000) for i in range(50)], time_base, 60)
        with self.assertRaisesRegex(ValueError, "timestamps"):
            check_packet_budget(cfg, good[:3] + good[4:], time_base, 60)
        cfg[1] = 2
        with self.assertRaisesRegex(ValueError, "hvcC"):
            check_packet_budget(cfg, good, time_base, 60)

    def test_renderer_timeout_resume(self):
        fence = "Last Train Below: GPU did not reach the completion fence"

        class Interrupted(Fake):
            failures = [fence]
            code = 1

            def renderer_cmd(self, start, count):
                request = len(self.starts)
                self.starts.append((start, count))
                fail = request < len(self.failures)
                # A failed child writes a short prefix of the next frame.
                # It must be overwritten completely by the new process.
                output = bytes(n for n in range(start, start + (2 if fail else count))
                               for _ in range(4)) + (b"xy" if fail else b"")
                err = self.failures[request] if fail else ""
                return [sys.executable, "-B", "-c",
                        f"import sys;sys.stdout.buffer.write({output!r});"
                        f"print({err!r},file=sys.stderr);sys.exit({self.code if fail else 0})"]

        def read(job, identity=None):
            frame = bytearray(4)
            return [(i, bytes(frame)) for i in
                    job.rendered_frames(21, 10, identity or job.identity(), frame)]

        with tempfile.TemporaryDirectory(dir=os.getenv("FILM_TEST_DIR")) as tmp:
            job = Interrupted(Path(tmp))
            job.failures = [fence, fence]
            self.assertEqual(read(job), [(i, bytes([i]) * 4) for i in range(21, 31)])
            self.assertEqual(job.starts, [(21, 10), (23, 8), (25, 6)])
            for err, code in ((fence, 0), (fence, 2), ("unknown error", 1),
                              ("Device lost during GPU submission", 1),
                              ("VK_ERROR_DEVICE_LOST\n" + fence, 1)):
                job = Interrupted(Path(tmp))
                job.failures, job.code = [err], code
                with self.assertRaises(EOFError):
                    read(job)
                self.assertEqual(job.starts, [(21, 10)])
            job = Interrupted(Path(tmp))
            job.failures = [fence] * 3
            with self.assertRaises(EOFError):
                read(job)
            self.assertEqual(len(job.starts), 3)
            job = Interrupted(Path(tmp))
            job.capture_duty = 45
            with self.assertRaises(EOFError):
                read(job)
            self.assertEqual(job.starts, [(21, 10)])
            logs = list((Path(tmp) / "diagnostics").glob("000021.*.log"))
            self.assertEqual(len(logs), 1)
            self.assertEqual(logs[0].read_text().strip(), fence)
            with job.renderer_log(21) as second:
                self.assertNotEqual(second.name, str(logs[0]))
            self.assertEqual(logs[0].read_text().strip(), fence)
            job = Interrupted(Path(tmp))
            with self.assertRaisesRegex(ValueError, "changed before retry"):
                read(job, {"files": "wrong"})
            self.assertEqual(job.starts, [(21, 10)])

    def test_exclusive_publication(self):
        with tempfile.TemporaryDirectory(dir=os.getenv("FILM_TEST_DIR")) as tmp:
            final = Path(tmp) / "000000.mkv"
            temp = final.with_suffix(".partial.mkv")
            final.write_bytes(b"completed")
            temp.write_bytes(b"competing writer")
            with self.assertRaises(FileExistsError):
                commit(temp, final, preserve=True)
            self.assertEqual(final.read_bytes(), b"completed")

    def test_preflight_preserves_completed_sections(self):
        with tempfile.TemporaryDirectory(dir=os.getenv("FILM_TEST_DIR")) as tmp:
            root = Path(tmp)
            old = Fake(root, 512)
            old.checkpoints([2])
            path = old.path(42)
            receipt = path.with_suffix(".json")
            # Capture schema as it was before per-section counts were added.
            legacy = load_record(receipt)
            legacy.pop("sampleCount")
            save(receipt, {**legacy, "recordSha256": digest(legacy)})
            original = receipt.read_bytes()
            movie = path.read_bytes()
            with self.assertRaisesRegex(ValueError, "complete"):
                Fake(root, 512, replan=True)
            for job in (Fake(root, (256, 128, 512)), Fake(root, (256, 128, 256), replan=True)):
                # Section 2 is outside the request and appears after section 0.
                with self.assertRaises(RuntimeError):
                    job.checkpoints([0])
                self.assertFalse(job.starts)
                self.assertFalse(job.path(0).exists())
            job = Fake(root, (256, 128, 512), replan=True)
            misplaced = job.parts / "000009.json"
            misplaced.write_bytes(original)
            with self.assertRaisesRegex(ValueError, "boundary"):
                job.checkpoints([0])
            misplaced.unlink()
            inconsistent = {**legacy, "sampleCount": 256}
            save(receipt, {**inconsistent, "recordSha256": digest(inconsistent)})
            with self.assertRaisesRegex(RuntimeError, "conflicting"):
                job.checkpoints([0])
            save(receipt, {**legacy, "recordSha256": digest("wrong")})
            with self.assertRaisesRegex(ValueError, "damaged"):
                job.checkpoints([0])
            mismatch = {**legacy, "pixelsSha256": digest("wrong pixels")}
            save(receipt, {**mismatch, "recordSha256": digest(mismatch)})
            with self.assertRaisesRegex(ValueError, "damaged"):
                job.checkpoints([0], deep=True)
            self.assertFalse(job.starts)
            for changes in (dict(api="dx12"), dict(files={"fake.exe": digest("changed")}),
                            dict(format="other"), dict(width=640), dict(height=360), dict(fps=30),
                            dict(frames=59), dict(chunk=20), dict(schema=1),
                            dict(otherSetting=True), dict(samples=[256, 3, 512])):
                with self.subTest(changes=changes):
                    record = json.loads(original)
                    del record["recordSha256"]
                    record["source"].update(changes)
                    save(receipt, {**record, "recordSha256": digest(record)})
                    before = receipt.read_bytes()
                    with self.assertRaises((ValueError, RuntimeError)):
                        job.checkpoints([0])
                    self.assertEqual(receipt.read_bytes(), before)
                    self.assertEqual(path.read_bytes(), movie)
                    self.assertFalse(job.starts)
            receipt.write_bytes(original)
            path.write_bytes(movie[:-1])
            with self.assertRaisesRegex(ValueError, "damaged"):
                job.checkpoints()
            self.assertEqual(path.read_bytes(), movie[:-1])
            path.write_bytes(movie)
            receipt.unlink()
            with self.assertRaisesRegex(ValueError, "incomplete"):
                job.checkpoints()
            self.assertFalse(job.starts)
            self.assertEqual(path.read_bytes(), movie)
            receipt.write_bytes(original)
            old_stamp = path.stat().st_mtime_ns, receipt.stat().st_mtime_ns
            job.checkpoints([0])
            self.assertEqual(job.starts, [0])
            self.assertEqual(path.read_bytes(), movie)
            self.assertEqual(receipt.read_bytes(), original)
            self.assertEqual(old_stamp, (path.stat().st_mtime_ns, receipt.stat().st_mtime_ns))

    def test_replanned_exports_and_verification(self):
        with tempfile.TemporaryDirectory(dir=os.getenv("FILM_TEST_DIR")) as tmp:
            root = Path(tmp)
            a = Fake(root, (512, 1024, 512))
            a.checkpoints([1])
            b = Fake(root, (256, 1024, 512), replan=True)
            b.checkpoints([0])
            plan = (256, 1024, 128)
            c = Fake(root, plan, replan=True)
            c.checkpoints()
            self.assertEqual([a.starts, b.starts, c.starts], [[21], [0], [42]])
            old = [load_record(c.path(i).with_suffix(".json")) for i, _ in SMALL.sections()]
            self.assertEqual([row["sampleCount"] for row in old], list(plan))
            snapshots = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in c.parts.iterdir()}
            with self.assertRaises(RuntimeError):
                Fake(root, plan).collect()
            with self.assertRaises(RuntimeError):
                Fake(root, (256, 1024, 256), replan=True).collect()
            with self.assertRaises(RuntimeError):
                Capture(c.ffmpeg, root, None, None, None, 4, SMALL).collect()
            records = c.collect(deep=True)
            self.assertEqual(records["sectionSamples"], list(plan))
            self.assertEqual(records["source"]["samples"], list(plan))
            self.assertEqual(records["sourceHashes"], [digest(x["source"]) for x in old])
            self.assertEqual(records["recordHashes"], [digest(x) for x in old])
            self.assertEqual(records["hashes"], [x["sha256"] for x in old])
            soundtrack(root / "film.wav", 48000)
            soundtrack(root / "cut.wav", 24000)

            def run(action, *args, use_plan=True):
                cmd = ["film.py", action, "--output", str(root), "--threads", "4",
                       "--preset", "veryfast", "--audio", str(root / "film.wav"),
                       "--cut-audio", str(root / "cut.wav"), *args]
                if use_plan:
                    cmd.extend(["--replan-unfinished", "--section-samples", "256,1024,128"])
                # The CLI receives a transferred set with no renderer installed.
                def factory(*params, **kw):
                    self.assertEqual(kw["spec"], Spec())
                    kw["spec"] = SMALL
                    return Capture(*params, **kw)
                with patch.object(film, "Capture", factory), patch.object(sys, "argv", cmd):
                    film.main()

            with self.assertRaises(SystemExit):
                run("verify", "--replan-unfinished", use_plan=False)
            for action in ("master", "social", "cut", "fallback"):
                with self.assertRaises(RuntimeError):
                    run(action, use_plan=False)
                run(action)
            for name in (film.MASTER, film.SOCIAL, film.CUT, film.FALLBACK):
                report = load_record((root / name).with_suffix(".json"))
                for key in ("sectionSamples", "source", "recordHashes", "sourceHashes"):
                    self.assertEqual(report[key], records[key])
                self.assertEqual(report["checkpointHashes"], records["hashes"])
            run("verify", "--target", "all", "--deep")
            with self.assertRaises(RuntimeError):
                run("verify", use_plan=False)
            for path, field, change in (
                    (root / "levels.json", "sectionSamples", [256, 512, 128]),
                    ((root / film.CUT).with_suffix(".json"), "recordHashes", [digest("bad")] * 3),
                    ((root / film.CUT).with_suffix(".json"), "sha256", digest("bad"))):
                original = path.read_bytes()
                data = load_record(path)
                data[field] = change
                save(path, {**data, "recordSha256": digest(data)})
                bad = path.read_bytes()
                with self.assertRaises(ValueError):
                    run("verify", "--target", "cut")
                self.assertEqual(path.read_bytes(), bad)
                path.write_bytes(original)
            for path, (content, stamp) in snapshots.items():
                self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), (content, stamp))
            c.parts.rename(root / "held")
            run("verify", "--target", "master")
            with self.assertRaisesRegex(ValueError, "mixed"):
                run("verify", "--target", "master", use_plan=False)
            with self.assertRaises(FileNotFoundError):
                run("verify", "--target", "master", "--deep")

    def test_lens_reconstruction(self):
        # Vary both the pupil footprint and distance from the frame edge.
        rng = np.random.default_rng(2506)
        a = rng.random((41, 39, 4), dtype=np.float32).astype("<f2")
        a[:, :, 3] = -rng.uniform(0., 58., a.shape[:2])
        a[12:19, 10:14, 3] = -4.
        a[13, 12, 0] = 19.
        a[0, 0] = (12., .25, .18, -31.)
        raw = a.view("<u2")
        steady = KERNELS[0][raw[:, :, 3]] == 0
        before = a[:, :, :3].astype(np.float32)
        after = reconstruct(raw, HALF, *KERNELS)
        np.testing.assert_array_equal(before[steady], after[steady])
        self.assertLess(after[0, 0, 0], before[0, 0, 0])
        self.assertGreater(after.min(), 0.)
        np.testing.assert_allclose(before.sum((0, 1), dtype=np.float64),
                                   after.sum((0, 1), dtype=np.float64), rtol=1.e-6)
        # Test a constant field and the ordinary alpha=1 capture contract.
        a[:, :, :3] = (1., .266, .012)
        np.testing.assert_array_equal(reconstruct(raw, HALF, *KERNELS), a[:, :, :3])
        a[:, :, :3] = before
        a[:, :, 3] = 1.
        np.testing.assert_array_equal(reconstruct(raw, HALF, *KERNELS), before)

    def test_section_samples_and_capture_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exe = root / "build" / "native" / "LastTrainBelow.exe"
            assets = root / "web" / "assets"
            shaders = exe.parent / "shaders"
            shaders.mkdir(parents=True)
            assets.mkdir(parents=True)
            exe.write_bytes(b"test")
            (shaders / "main.spv").write_bytes(b"shader")
            for name in ("rail.bin", "ao-occluder.bin", "ao-bent.bin"):
                (assets / name).write_bytes(b"dev")

            def build(n):
                return Capture(None, root, exe, "vulkan", n, 2, SMALL)

            for invalid in (0, 3, 8192, (), (32, 64), (16, 127, 256)):
                with self.assertRaises(ValueError):
                    build(invalid)
            job = build((256, 1024, 512))
            before = job.identity()
            self.assertEqual(before, json.loads(json.dumps(before)))
            self.assertEqual(before["samples"], [256, 1024, 512])
            self.assertNotEqual(before, build(256).identity())
            for start, count in SMALL.sections():
                cmd = job.renderer_cmd(start, count)
                self.assertEqual(int(cmd[cmd.index("--samples") + 1]), job.samples[start // 21])
            with self.assertRaisesRegex(ValueError, "crosses"):
                job.renderer_cmd(20, 2)
            (assets / "film.mp4").write_bytes(b"ignored")
            self.assertEqual(before, job.identity())
            installed = exe.parent / "assets"
            assets.rename(installed)
            self.assertEqual(before, job.identity())
            (installed / "rail.bin").write_bytes(b"different")
            self.assertNotEqual(before, job.identity())

    def test_production_timeline(self):
        s = Spec()
        self.assertEqual((s.width, s.height, s.frames), (3840, 2160, 4320))
        self.assertEqual((len(list(s.sections())), s.chunk, s.cut_frames), (18, 240, 720))
        actual = [start + i for start, a, b in film.cut_spans(s) for i in range(a, b, 2)]
        self.assertEqual(actual, [i for a, b in s.cuts for i in range(a, b, 2)])
        self.assertIn(11 * 60, actual)
        self.assertEqual(actual[-1], 68 * 60 - 2)

    def test_paced_sections(self):
        expected = [i for a, b in Spec().cuts for i in range(a, b, 2)]
        for seconds in (1, 2, 4):
            spec = Spec(chunk=60 * seconds)
            self.assertEqual(len(list(spec.sections())), 72 // seconds)
            samples = [128 if i == 0 else 512 for i, _ in spec.sections()]
            job = Capture(None, Path("."), Path("player"), "dx12", samples, 2,
                          spec, capture_duty=53)
            self.assertEqual([i + n for i, a, b in film.cut_spans(spec)
                              for n in range(a, b, 2)], expected)
            for start, count in spec.sections():
                cmd = job.renderer_cmd(start, count)
                self.assertEqual(cmd[cmd.index("--samples") + 1], "128" if start == 0 else "512")
                self.assertEqual(cmd[-2:], ["--capture-duty", "53"])
            with self.assertRaises(ValueError):
                job.renderer_cmd(spec.chunk - 1, 2)
        for pct in (-1, .1, True, 100, 200):
            with self.assertRaises(ValueError):
                Capture(None, Path("."), None, "dx12", 1, 2, capture_duty=pct)
        cmd = Capture(None, Path("."), None, "dx12", 1, 2).renderer_cmd(0, 1)
        self.assertNotIn("--capture-duty", cmd)
        self.assertNotIn("--share-gpu", cmd)
        guarded = Capture(None, Path("."), None, "dx12", 256, 2,
                          capture_duty=53, share_gpu=True)
        self.assertEqual(guarded.renderer_cmd(0, 1)[-3:],
                         ["--capture-duty", "53", "--share-gpu"])
        gaps = Capture(None, Path("."), None, "dx12", 256, 2, capture_duty=84,
                       share_gpu=True, capture_gaps=True)
        self.assertEqual(gaps.renderer_cmd(0, 1)[-4:],
                         ["--capture-duty", "84", "--share-gpu", "--capture-gaps"])
        for api, shared in [("vulkan", True), ("dx12", False)]:
            with self.assertRaisesRegex(ValueError, "--capture-gaps"):
                Capture(None, Path("."), None, api, 256, 2, capture_duty=53,
                        share_gpu=shared, capture_gaps=True)
        for duty, samples in [(0, 2), (53, 1), (53, [2, 1, 2])]:
            with self.assertRaisesRegex(ValueError, "--share-gpu"):
                Capture(None, Path("."), None, "dx12", samples, 2, SMALL,
                        capture_duty=duty, share_gpu=True)

    def test_grade(self):
        raw = np.ones((4, 8, 4), dtype="<f2")
        dst = np.empty((3, 4, 8), dtype="<u2")
        stats = grade(raw, dst)
        self.assertAlmostEqual(stats["maxRGB"], 203)
        self.assertAlmostEqual(stats["meanMaxRGB"], 203)
        self.assertTrue(np.all(dst == 2378))
        raw[:2, :2, :3] = 0
        raw[:2, 2:4, :3] = 100
        raw[:2, 4:6, :3] = [1, 0, 0]
        raw[:2, 6:, :3] = -1
        stats = grade(raw, dst)
        self.assertAlmostEqual(stats["maxRGB"], 1000, places=6)
        self.assertEqual(stats["negativePixels"], 4)
        self.assertEqual(stats["aboveWhitePixels"], 4)
        self.assertTrue(np.all(dst[:, 0, 0] == 0))
        np.testing.assert_allclose(PQ_NITS[dst[:, 0, 4]], [14.03, 3.33, 127.36], atol=0.3)
        sdr = np.zeros((3, 2, 4), dtype="<u2")
        trim_sdr(dst, sdr)
        self.assertGreater(sdr[2, 0, 2], 58000)
        self.assertLess(sdr[0, 0, 2], 3000)
        self.assertTrue(np.all(sdr[:, 1, 0] > 58000))
        self.assertTrue(np.all(sdr[:, 0, 1] > 65000))
        raw[0, 0, 1] = np.nan
        with self.assertRaisesRegex(ValueError, "non-finite"):
            grade(raw, dst)

    def test_levels_and_partial_frame(self):
        rows = [dict(frame=8, maxRGB=310.4, meanMaxRGB=31.1, meanY=23.4),
                dict(frame=9, maxRGB=201.1, meanMaxRGB=122.0, meanY=35.5)]
        levels = light_levels(rows)
        self.assertEqual((levels["MaxCLL"], levels["MaxFALL"]), (311, 122))
        self.assertEqual((levels["MaxCLLFrame"], levels["MaxFALLFrame"]), (8, 9))
        with self.assertRaisesRegex(EOFError, "missing 2"):
            read_into(io.BytesIO(b"123456"), bytearray(8), 4)

    def test_movie(self):
        with tempfile.TemporaryDirectory(prefix="film-", dir=os.getenv("FILM_TEST_DIR")) as tmp:
            root = Path(tmp)
            job = Fake(root)
            job.checkpoints([1])
            # A damaged CRC can leave all decoded pixels intact. Depending
            # on the FFmpeg build it can also leave a successful exit code.
            # The reference file itself must stay readable.
            with av.open(str(job.path(21))) as media:
                packet = bytes(next(media.demux(media.streams.video[0])))
            raw = bytearray(job.path(21).read_bytes())
            raw[raw.index(packet) + len(packet) - 1] ^= 1
            damaged = root / "bad-crc.mkv"
            damaged.write_bytes(raw)
            with self.assertRaises((ValueError, subprocess.CalledProcessError)):
                job.pixel_hash(damaged, 21)
            for count in (20, 22):
                with self.assertRaisesRegex(ValueError, "FFV1 packet"):
                    job.pixel_hash(job.path(21), count)
            other = Capture(job.ffmpeg, root, None, "vulkan", 1, 4, Spec(180, 320))
            with self.assertRaisesRegex(ValueError, "FFV1 dimensions"):
                other.pixel_hash(job.path(21), 21)
            job.checkpoints()
            self.assertEqual(job.starts, [21, 0, 42])
            job.samples += 1
            with self.assertRaisesRegex(RuntimeError, "changed source"):
                job.checkpoints()
            job.samples -= 1
            with job.path(21).open("r+b") as f:
                f.seek(128)
                f.write(bytes([f.read(1)[0] ^ 0x01]))
                f.truncate()
            with self.assertRaisesRegex(ValueError, "damaged checkpoint"):
                job.collect()
            job.checkpoints()
            self.assertEqual(job.starts, [21, 0, 42, 21])
            records = job.collect(deep=True)
            self.assertEqual(records["levels"]["MaxCLL"], 1000)
            wav, teaser = root / "film.wav", root / "cut.wav"
            soundtrack(wav, 48000)
            soundtrack(teaser, 24000)
            with self.assertRaises(ValueError):
                film.check_audio(teaser, 60, 60)
            hdr = film.finish(job, True, wav, records, "veryfast")
            sdr = film.finish(job, False, teaser, records, "veryfast")
            web = film.finish(job, False, wav, records, "veryfast", fallback=True)
            full = film.finish(job, False, wav, records, "veryfast", social=True)
            self.assertEqual((full["width"], full["height"], full["frames"], full["fps"]), (160, 90, 60, 60))
            self.assertEqual(full["sourceRanges"], ((0, 60),))
            self.assertEqual(full["audioSamples"], 48000)
            self.assertEqual(full["nclx"], (1, 1, 1, 0))
            self.assertEqual(full["vui"], full["nclx"])
            self.assertEqual(full["audioSha256"], hdr["audioSha256"])
            self.assertEqual(full["checkpointHashes"], hdr["checkpointHashes"])
            self.assertEqual((web["width"], web["height"], web["frames"]), (106, 60, 30))
            self.assertEqual(web["sourceRanges"], ((0, 60),))
            self.assertEqual(web["audioSamples"], 48000)
            self.assertEqual(web["vui"], (1, 1, 1, 0))
            self.assertEqual(web["nclx"], web["vui"])
            with self.assertRaisesRegex(ValueError, "two-pass"):
                film.finish(job, False, wav, records, "slow", social=True, web_two_pass=True)
            # If staging fails, the viewer must keep the last verified movie.
            with patch.object(film, "stream_trim", side_effect=RuntimeError("short read")):
                with self.assertRaisesRegex(RuntimeError, "short read"):
                    film.finish(job, False, wav, records, "slow", fallback=True, web_two_pass=True)
            self.assertEqual(film.sha256(root / film.FALLBACK), web["sha256"])
            self.assertFalse(list(root.glob("web-*")))
            staged = film.finish(job, False, wav, records, "slower", fallback=True, web_two_pass=True)
            self.assertIsNone(staged["crf"])
            self.assertEqual((staged["passes"], staged["videoKbps"]), (2, 2590))
            for key in ("width", "height", "frames", "sourceRanges", "audioSamples", "audioSha256",
                        "vui", "nclx", "checkpointHashes", "recordHashes", "sectionSamples"):
                self.assertEqual(staged[key], web[key], key)
            reread = film.finish(job, False, records=records, fallback=True)
            self.assertEqual(reread["sha256"], staged["sha256"])
            self.assertFalse(list(root.glob("web-*")))
            self.assertEqual(hdr["nclx"], (9, 16, 9, 0))
            self.assertEqual(sdr["nclx"], (1, 1, 1, 0))
            self.assertEqual(hdr["sei"]["MaxCLL"], 1000)
            self.assertEqual(sdr["frames"], 15)
            # An unchanged single plan still exports and verifies with no
            # sample arguments or renderer on the machine doing the encode.
            transferred = Capture(job.ffmpeg, root, None, None, None, 4, SMALL)
            summary = transferred.verification_records()
            verified = film.finish(transferred, True, records=summary)
            self.assertEqual(verified["sectionSamples"], [1] * 3)
            # Preserve the original schema for detached pre-schedule exports.
            for path in (root / "levels.json", (root / film.MASTER).with_suffix(".json")):
                data = load_record(path)
                for key in ("sectionSamples", "sourceHashes", "recordHashes"):
                    del data[key]
                if path.name != "levels.json":
                    del data["source"]
                save(path, data)
            legacy = transferred.verification_records()
            self.assertEqual(film.finish(transferred, True, records=legacy)["sectionSamples"], [1]*3)

            with av.open(str(root / film.MASTER)) as video:
                first = next(video.decode(video=0)).to_ndarray(format="yuv420p10le")
                # Nominal black, diffuse white and 1000 cd/m² in PQ limited range.
                np.testing.assert_allclose(first[30, [20, 100, 140]], [64, 573, 723], atol=4)
            with av.open(str(root / film.CUT)) as video:
                actual = [int(f.to_ndarray(format="yuv420p")[15, 150])
                          for f in video.decode(video=0)]
            expected = []
            for a, b in SMALL.cuts:
                for frame in range(a, b, 2):
                    v = 0.04 + frame / 80
                    if v > 0.4:
                        v = 1 - 0.6 * math.exp((0.4 - v) / 0.6)
                    expected.append(16 + 219 * v ** (1 / 2.4))
            np.testing.assert_allclose(actual, expected, atol=4)

            # A decoder can still expose correct VUI when the MP4 colour tag is wrong.
            broken = root / "bad-container.mp4"
            buf = bytearray((root / film.MASTER).read_bytes())
            pos = buf.index(b"colrnclx") + 8
            buf[pos:pos+4] = bytes.fromhex("00020002")
            broken.write_bytes(buf)
            self.assertEqual(read_nclx(broken, b"hvc1"), (2, 2, 9, 0))
            self.assertEqual(read_headers(job.ffmpeg, broken, True, records["levels"])[0],
                             (9, 16, 9, 0))
            with self.assertRaisesRegex(ValueError, "colr/nclx"):
                audit(job.ffmpeg, broken, 320, 180, 60, 60, True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["synthetic"]:
        synthetic(*map(int, sys.argv[2:]))
    else:
        unittest.main()
