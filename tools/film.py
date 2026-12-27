"""Render, resume, encode and audit Last Train Below. See docs/FILM.md."""

import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import wave

import av
import numba
import numpy as np

from film_audit import DISPLAY, MASTER_BUFFER, MASTER_RATE, audit, require, sha256
from film_capture import Capture, FPS, ROOT, Spec, digest, load_record, pipe, read_into, save, schedule
from film_color import trim_sdr

HDR = ["-color_primaries", "bt2020", "-color_trc", "smpte2084",
       "-colorspace", "bt2020nc", "-color_range", "tv", "-chroma_sample_location", "topleft"]
SDR = ["-color_primaries", "bt709", "-color_trc", "bt709",
       "-colorspace", "bt709", "-color_range", "tv", "-chroma_sample_location", "left"]
MASTER = "Last-Train-Below-2160p60-HDR.mp4"
SOCIAL = "Last-Train-Below-1080p60-X.mp4"
CUT = "Last-Train-Below-1080p30-X.mp4"
FALLBACK = "film.mp4"


def ffmpeg_path(explicit=None):
    ffmpeg = explicit or os.getenv("FFMPEG_BINARY") or shutil.which("ffmpeg")
    if not ffmpeg:
        try:
            import imageio_ffmpeg
            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        except ImportError:
            raise SystemExit("Install FFmpeg or set --ffmpeg to the executable") from None
    return str(ffmpeg)


def check_audio(path, frames, fps):
    with wave.open(str(path), "rb") as f:
        expected = (2, 3, 48000, frames * 48000 // fps)
        actual = (f.getnchannels(), f.getsampwidth(), f.getframerate(), f.getnframes())
        require(actual == expected, f"expected stereo PCM24, 48 kHz, {expected[-1]} samples: {actual}")
        require(len(f.readframes(expected[-1])) == expected[-1] * 6, f"truncated audio {path}")


def doctor(ffmpeg, folder, renderer, threads):
    def query(option):
        return subprocess.check_output([ffmpeg, "-hide_banner", option],
                                       stderr=subprocess.STDOUT).decode(errors="replace")
    for flag, names in (("-encoders", ("libx264", "libx265", "ffv1", " aac ")),
                        ("-bsfs", ("trace_headers",)), ("-filters", (" zscale ",))):
        listing = query(flag)
        for name in names:
            require(name in listing, f"FFmpeg missing {name}")
    print(query("-version").splitlines()[0])
    print(f"PyAV {av.__version__}, NumPy {np.__version__}, Numba {numba.__version__}")
    print(f"{threads} CPU workers, {shutil.disk_usage(folder).free / 1e9:.1f} GB available")
    print("Renderer present" if renderer.is_file() else "Renderer absent (needed for checkpoints)")
    print("CPU tools ready. No renderer or GPU was invoked.")


def convert_filter(hdr, size=None):
    # Keep the transfer unchanged. The input already contains display code values.
    prim, trc, matrix, loc, pix = (
        ("bt2020", "smpte2084", "bt2020nc", "topleft", "yuv420p10le") if hdr else
        ("bt709", "bt709", "bt709", "left", "yuv420p"))
    resize = "" if size is None else f"w={size[0]}:h={size[1]}:"
    return (f"zscale={resize}min=gbr:pin={prim}:tin={trc}:rin=full:"
            f"m={matrix}:p={prim}:t={trc}:r=limited:chromal={loc}:"
            f"filter=spline36:dither=error_diffusion,format={pix},setsar=1")


def audio_mux(audio, fps):
    return ["-i", audio, "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1",
            "-c:a", "aac", "-profile:a", "aac_low", "-b:a", "320k" if fps == FPS else "192k",
            "-ar", "48000", "-ac", "2", "-fps_mode", "passthrough",
            "-movflags", "+faststart+write_colr", "-video_track_timescale", "60000"]


def encode_hdr(job, audio, path, levels, preset, crf):
    s = job.spec
    playlist = job.folder / "master.ffconcat"
    playlist.write_text("ffconcat version 1.0\n" + "".join(
        f"file checkpoints/{job.path(start).name}\n" for start, _ in s.sections()), encoding="ascii")
    # Feed raw PQ Y'CbCr through a direct pipe. Frame number defines timing,
    # independent of Matroska's millisecond timestamp rounding at 60 fps.
    decode = [*job.command, "-filter_threads", str(job.threads), "-threads", str(job.threads),
              "-f", "concat", "-safe", "1", "-i", playlist, "-map", "0:v:0",
              "-vf", convert_filter(True), "-fps_mode", "passthrough", "-pix_fmt", "yuv420p10le",
              "-f", "rawvideo", "pipe:1"]
    x265 = (f"pools={job.threads}:log-level=error:colorprim=bt2020:transfer=smpte2084:"
            "colormatrix=bt2020nc:range=limited:chromaloc=2:hdr10=1:hdr10-opt=1:"
            "keyint=120:min-keyint=12:open-gop=0:aq-mode=3:"
            f"master-display={DISPLAY}:max-cll={levels['MaxCLL']},{levels['MaxFALL']}")
    if (s.width, s.height, FPS) == (3840, 2160, 60):
        x265 += (f":level-idc=5.1:high-tier=1:vbv-maxrate={MASTER_RATE // 1000}:"
                 f"vbv-bufsize={MASTER_BUFFER // 1000}:hrd=1")
    encode = [*job.command, "-stats", "-stats_period", "15", "-f", "rawvideo",
              "-video_size", f"{s.width}x{s.height}", "-pixel_format", "yuv420p10le",
              "-framerate", str(FPS), *HDR, "-i", "pipe:0", *audio_mux(audio, FPS),
              "-c:v", "libx265", "-profile:v", "main10", "-tag:v", "hvc1",
              "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p10le", *HDR,
              "-x265-params", x265, path]
    with pipe(decode, stdout=subprocess.PIPE) as reader:
        subprocess.run(encode, stdin=reader.stdout, check=True)


def cut_spans(s, step=2):
    require(step in (1, 2), "choose full rate or half rate")
    for a, b in s.cuts:
        require(0 <= a < b <= s.frames and (b - a) % step == 0, "invalid edit duration")
        for start, count in s.sections():
            first = max(a, start)
            first += (first - a) % step
            stop = min(b, start + count)
            if first < stop:
                yield start, first - start, stop - start


def sdr_input(job, s, fps):
    width, height = s.width // 2, s.height // 2
    return [*job.command, "-filter_threads", str(job.threads), "-stats", "-stats_period", "15",
            "-f", "rawvideo", "-video_size", f"{width}x{height}", "-pixel_format", "gbrp16le",
            "-framerate", str(fps), "-color_primaries", "bt709", "-color_trc", "bt709",
            "-colorspace", "rgb", "-color_range", "pc", "-i", "pipe:0"]


def encode_cut(job, audio, path, preset, s, size=None, *, social=False):
    step = 1 if social else 2
    fps = FPS // step
    if social:
        require(size is None, "the full-rate SDR film uses half resolution")
        crf, rate, buf, level = "13", "24M", "24M", "4.2"
    elif size:
        crf, rate, buf, level = "15", "2350k", "4M", "4.1"
    else:
        crf, rate, buf, level = "14", "20M", "20M", "4.1"
    encode = [*sdr_input(job, s, fps), *audio_mux(audio, fps),
              "-vf", convert_filter(False, size), "-c:v", "libx264", "-profile:v", "high",
              "-tag:v", "avc1", "-level:v", level, "-threads:v", str(job.threads),
              "-preset", preset, "-crf", crf, "-maxrate", rate, "-bufsize", buf,
              "-pix_fmt", "yuv420p", *SDR, "-x264-params",
              f"colorprim=bt709:transfer=bt709:colormatrix=bt709:keyint={fps*2}:min-keyint=12:ref=4",
              path]
    stream_trim(job, s, step, encode)


def stream_trim(job, s, step, encode):
    width, height = s.width // 2, s.height // 2
    src = np.empty((3, s.height, s.width), dtype="<u2")
    dst = np.empty((3, height, width), dtype="<u2")
    with pipe(encode, stdin=subprocess.PIPE) as writer:
        for start, first, stop in cut_spans(s, step):
            select = f"select='between(n,{first},{stop-1})*not(mod(n-{first},{step}))'"
            decode = [*job.command, "-threads", str(job.threads), "-i", job.path(start),
                      "-map", "0:v:0", "-vf", select, "-pix_fmt", "gbrp12le",
                      "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1"]
            with pipe(decode, stdout=subprocess.PIPE) as reader:
                for i in range(first, stop, step):
                    read_into(reader.stdout, src, start + i)
                    trim_sdr(src, dst)
                    writer.stdin.write(memoryview(dst).cast("B"))
                require(not reader.stdout.read(1), "cut selected too many frames")


def encode_web(job, audio, path, preset, s, size):
    """Allocate a fixed video budget over the whole film, with one SDR conversion."""
    fps = FPS // 2
    w, h = size
    frames = s.cut_frames
    # x264 must see exactly the same chroma samples and frame order in both passes.
    with tempfile.TemporaryDirectory(dir=job.folder, prefix="web-") as tmp:
        raw = Path(tmp) / "bt709.yuv"
        stats = Path(tmp) / "bits"
        expected = frames * w * h * 3 // 2
        require(shutil.disk_usage(tmp).free >= expected + 128 * 1024**2,
                "not enough room for the temporary 4:2:0 frames")
        convert = [*sdr_input(job, s, fps), "-vf", convert_filter(False, size),
                   "-c:v", "rawvideo", "-pix_fmt", "yuv420p", "-f", "rawvideo", raw]
        stream_trim(job, s, 2, convert)
        require(raw.stat().st_size == expected, "incorrect browser frame count")
        source = [*job.command, "-f", "rawvideo", "-video_size", f"{w}x{h}",
                  "-pixel_format", "yuv420p", "-framerate", str(fps), *SDR, "-i", raw]
        video = ["-c:v", "libx264", "-profile:v", "high", "-level:v", "4.1",
                 "-threads:v", str(job.threads), "-preset", preset, "-pix_fmt", "yuv420p", *SDR,
                 "-b:v", "2590k", "-maxrate", "8M", "-bufsize", "12M", "-x264-params",
                 "colorprim=bt709:transfer=bt709:colormatrix=bt709:keyint=60:min-keyint=12:ref=4:"
                 "aq-mode=3:aq-strength=0.95:deblock=-1,-1:rc-lookahead=120:qcomp=0.65", "-passlogfile", stats]
        subprocess.run([*source, "-map", "0:v:0", "-an", "-fps_mode", "passthrough", *video,
                        "-pass", "1", "-f", "null", "-"], stdout=subprocess.DEVNULL, check=True)
        subprocess.run([*source, *audio_mux(audio, fps), *video, "-pass", "2", "-tag:v", "avc1", path],
                       check=True)


def finish(job, hdr, audio=None, records=None, preset="slow", crf=13, *,
           fallback=False, social=False, web_two_pass=False):
    """Commit a new export only after layout, decode, timing and metadata pass."""
    s = job.spec
    require(sum((hdr, fallback, social)) <= 1, "choose a single export")
    require(not web_two_pass or fallback, "two-pass mode is for the browser film")
    if fallback or social:
        s = replace(s, cuts=((0, s.frames),))
    size = (s.width // 3 & ~1, s.height // 3 & ~1) if fallback else None
    target = job.folder / (SOCIAL if social else FALLBACK if fallback else MASTER if hdr else CUT)
    levels = records["levels"] if records and hdr else None
    if hdr:
        args = s.width, s.height, s.frames, FPS
    elif social:
        args = s.width // 2, s.height // 2, s.frames, FPS
    else:
        args = (*(size or (s.width // 2, s.height // 2)), s.cut_frames, FPS // 2)
    current = target
    if audio is not None:
        job.validate_manifest(records)
        check_audio(audio, args[2], args[3])
        audio_hash = sha256(audio)
        current = target.with_suffix(".partial.mp4")
        if hdr:
            require(levels["MaxCLL"] > 203, "no HDR highlights above diffuse white")
            encode_hdr(job, audio, current, levels, preset, crf)
        elif web_two_pass:
            encode_web(job, audio, current, preset, s, size)
        else:
            encode_cut(job, audio, current, preset, s, size, social=social)
    report = audit(job.ffmpeg, current, *args, hdr, levels, job.threads)
    if fallback:
        require(report["bytes"] < 25 * 1024**2, "browser preview too large")
    if social:
        require(report["bytes"] < 512 * 1024**2, "social video too large")
    report["file"] = target.name
    receipt = target.with_suffix(".json")
    ranges = [[0, s.frames]] if hdr else s.cuts
    provenance = ("source", "sectionSamples", "sourceHashes", "recordHashes")
    if audio is not None:
        require(sha256(audio) == audio_hash, "soundtrack changed during encoding")
        report.update(audioSha256=audio_hash, checkpointHashes=records["hashes"],
                      preset=preset, crf=crf if hdr else 13 if social else 15 if fallback else 14,
                      sourceRanges=ranges, **{k: records[k] for k in provenance})
        if web_two_pass:
            report.update(crf=None, passes=2, videoKbps=2590, maximumKbps=8000, bufferKbits=12000)
        os.replace(current, target)
        save(receipt, {**report, "recordSha256": digest(report)})
    elif receipt.exists():
        previous = load_record(receipt, legacy=not job.replan)
        require(digest({k: previous[k] for k in report}) == digest(report) and
                digest(previous["sourceRanges"]) == digest(ranges),
                f"{target.name} does not match its export report")
        if records:
            require(previous["checkpointHashes"] == records["hashes"],
                    "export checkpoint hashes differ")
        report["checkpointHashes"] = previous["checkpointHashes"]
        if "sectionSamples" in previous:
            job.validate_manifest({**previous, "hashes": previous["checkpointHashes"]})
            for key in provenance:
                if records:
                    require(digest(previous[key]) == digest(records[key]),
                            f"export {key} differs from checkpoint records")
                report[key] = previous[key]
        else:
            require(not job.replan, "missing export section samples")
            if records:
                report["sectionSamples"] = schedule(records["source"]["samples"], s)
    elif job.replan or job.expect_samples:
        raise ValueError(f"missing export report {receipt.name}")
    print(json.dumps(report, indent=2))
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["doctor", "checkpoints", "master", "social", "cut", "fallback",
                                       "verify", "all"])
    p.add_argument("--output", type=Path, required=True, help="directory for local film outputs")
    p.add_argument("--ffmpeg", help="FFmpeg executable, defaults to FFMPEG_BINARY or PATH")
    p.add_argument("--renderer", type=Path, default=ROOT / "build/native/LastTrainBelow.exe")
    p.add_argument("--api", choices=["dx12", "vulkan"], help="capture API, default dx12")
    p.add_argument("--chunk-seconds", type=int, choices=(1, 2, 4), default=4,
                   help="length of each lossless checkpoint in seconds")
    p.add_argument("--capture-duty", type=int, default=0,
                   help="target GPU time percentage for offline capture, 0 for unrestricted")
    p.add_argument("--share-gpu", action="store_true",
                   help="with --capture-duty and multiple samples, wait for adapter memory")
    p.add_argument("--capture-gaps", action="store_true",
                   help="with --share-gpu on DX12, pause between sample groups under pressure")
    p.add_argument("--retain-frames", action="store_true",
                   help="keep completed frames of a one-second shared DX12 section in host RAM")
    p.add_argument("--resume-prefix",
                   help="ID of a reviewed raw prefix for one unfinished section")
    sampling = p.add_mutually_exclusive_group()
    sampling.add_argument("--samples", type=int, help="samples averaged by renderer, default 8")
    sampling.add_argument("--section-samples", type=lambda s: tuple(map(int, s.split(","))),
                          help="comma-separated sample counts, one per checkpoint")
    p.add_argument("--replan-unfinished", action="store_true",
                   help="accept earlier plans only where every completed section matches its requested count")
    p.add_argument("--sections", type=int, nargs="+", help="zero-based checkpoint indices")
    p.add_argument("--audio", type=Path, help="72 second film.wav")
    p.add_argument("--cut-audio", type=Path, help="24 second cut.wav")
    p.add_argument("--preset", choices=["slow", "slower", "medium", "fast", "veryfast"], default="slow")
    p.add_argument("--crf", type=int, default=13, help="x265 constant rate factor")
    p.add_argument("--web-two-pass", action="store_true",
                   help="use two x264 passes for the browser film (about 3 GB of temporary space)")
    p.add_argument("--threads", type=int, default=min(32, numba.config.NUMBA_NUM_THREADS))
    p.add_argument("--target", choices=["master", "social", "cut", "both", "fallback", "all"], default="both",
                   help="which files to verify")
    p.add_argument("--deep", action="store_true", help="decode and hash all checkpoint pixels again")
    args = p.parse_args()
    if args.web_two_pass and args.command not in ("fallback", "all"):
        p.error("--web-two-pass applies to fallback or all")
    if args.sections is not None and args.command != "checkpoints":
        p.error("--sections applies to checkpoints only")
    if args.replan_unfinished and (args.section_samples is None or args.command == "doctor"):
        p.error("--replan-unfinished requires --section-samples and a capture, encode or verify command")
    capture_class = Capture
    if args.resume_prefix is not None and not args.retain_frames:
        p.error("--resume-prefix requires --retain-frames")
    if args.retain_frames:
        if not (args.command in ("all", "checkpoints") and args.api == "dx12" and
                args.capture_gaps and args.share_gpu and args.capture_duty and
                args.replan_unfinished and args.chunk_seconds == 1):
            p.error("--retain-frames requires one-second capture with --api dx12, --capture-gaps, "
                    "--share-gpu, --capture-duty and --replan-unfinished")
        if args.resume_prefix is not None and not (
                args.command == "checkpoints" and args.sections and len(args.sections) == 1 and
                re.fullmatch(r"[0-9]{6}-[a-f0-9]{32}", args.resume_prefix) and
                int(args.resume_prefix[:6]) == args.sections[0] * FPS):
            p.error("--resume-prefix must name a prefix for exactly one selected section")
        try:
            from psutil import virtual_memory
            virtual_memory()
        except ImportError:
            p.error("Install psutil for the optional host memory check")
        from film_retain import PrefixCapture
        capture_class = PrefixCapture
    require(1 <= args.threads <= numba.config.NUMBA_NUM_THREADS, "invalid CPU worker count")
    require(0 <= args.crf <= 51, "invalid CRF")
    numba.set_num_threads(args.threads)
    ffmpeg = ffmpeg_path(args.ffmpeg)
    folder = args.output.resolve()
    folder.mkdir(exist_ok=True, parents=True)
    audio = args.audio or folder.parent / "audio/film.wav"
    cut_audio = args.cut_audio or audio.with_name("cut.wav")
    job = capture_class(ffmpeg, folder, args.renderer.resolve(), args.api,
                        args.section_samples or args.samples, args.threads,
                        spec=Spec(chunk=args.chunk_seconds*FPS), replan=args.replan_unfinished,
                        capture_duty=args.capture_duty, share_gpu=args.share_gpu,
                        capture_gaps=args.capture_gaps)
    if args.resume_prefix is not None:
        if args.sections[0] * FPS in job.present():
            p.error("The specified section already has a checkpoint or receipt")
        job.recover_id = args.resume_prefix
    if args.command == "doctor":
        return doctor(ffmpeg, folder, job.renderer, args.threads)
    if args.command in ("checkpoints", "all"):
        job.checkpoints(args.sections, deep=args.deep)
        if args.command == "checkpoints":
            return
    if args.command == "verify":
        records = job.verification_records(args.deep)
        for hdr, name in ((True, "master"), (False, "cut")):
            if args.target in ("all", "both", name):
                finish(job, hdr, records=records)
        if args.target in ("all", "social"):
            finish(job, False, records=records, social=True)
        if args.target in ("all", "fallback"):
            finish(job, False, records=records, fallback=True)
        return
    # "all" already decoded existing sections in preflight and verified each
    # freshly captured FFV1 stream. Still compare all file hashes here.
    records = job.collect(args.deep and args.command != "all")
    if args.command in ("all", "master"):
        finish(job, True, audio, records, args.preset, args.crf)
    if args.command in ("all", "social"):
        finish(job, False, audio, records, args.preset, social=True)
    if args.command in ("all", "cut"):
        finish(job, False, cut_audio, records, args.preset)
    if args.command in ("all", "fallback"):
        finish(job, False, audio, records, args.preset, fallback=True, web_two_pass=args.web_two_pass)


if __name__ == "__main__":
    main()
