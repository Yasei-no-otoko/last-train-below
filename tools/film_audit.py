"""Independent ISO BMFF, SPS/VUI, HDR SEI and timeline checks for final files."""

import hashlib
import re
import struct
import subprocess
from fractions import Fraction

import av

# The 2160p60 master uses Main 10, Level 5.1 High tier. The VBV target
# leaves headroom below both High-tier limits in x265's level table.
MASTER_RATE = 136_000_000
MASTER_BUFFER = 48_000_000

# Virtual mastering target, D65 BT.2020, 1000 to 0.0001 cd/m².
DISPLAY = "G(8500,39850)B(6550,2300)R(35400,14600)WP(15635,16450)L(10000000,1)"
DISPLAY_SEI = {
    "display_primaries_x[0]": 8500, "display_primaries_y[0]": 39850,
    "display_primaries_x[1]": 6550, "display_primaries_y[1]": 2300,
    "display_primaries_x[2]": 35400, "display_primaries_y[2]": 14600,
    "white_point_x": 15635, "white_point_y": 16450,
    "max_display_mastering_luminance": 10000000, "min_display_mastering_luminance": 1,
}


def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _boxes(f, start, end):
    while start < end:
        require(end - start >= 8, "truncated MP4 box header")
        f.seek(start)
        size, name = struct.unpack(">I4s", f.read(8))
        if size == 1:
            size, = struct.unpack(">Q", f.read(8))
        elif size == 0:
            size = end - start
        require(f.tell() <= start + size <= end, f"invalid {name!r} size")
        yield name, f.tell(), start + size
        start += size


def read_nclx(path, sample_type):
    """Read colr only inside a video sample entry. Skip mdat by seeking."""
    with path.open("rb") as f:
        ranges = [(0, path.stat().st_size)]
        for kind in (b"moov", b"trak", b"mdia", b"minf", b"stbl", b"stsd", sample_type, b"colr"):
            skip = {b"stsd": 8, sample_type: 78}.get(kind, 0)
            ranges = [(p + skip, q) for start, end in ranges for name, p, q
                      in _boxes(f, start, end) if name == kind]
        require(len(ranges) == 1, "expected one video sample colr box")
        p, q = ranges[0]
        require(q - p == 11, "expected nclx payload")
        f.seek(p)
        scheme, prim, trc, matrix, flags = struct.unpack(">4sHHHB", f.read(11))
        require(scheme == b"nclx", "unexpected colour type in MP4")
        return prim, trc, matrix, flags >> 7


def high_tier(value):
    require((value("general_profile_idc"), value("general_tier_flag"), value("general_level_idc"))
            == (2, 1, 153), "expected HEVC Main 10, High tier, Level 5.1")
    require(value("vui_hrd_parameters_present_flag") == value("nal_hrd_parameters_present_flag") == 1,
            "missing HEVC NAL HRD parameters")
    rate = (value("bit_rate_value_minus1[0]") + 1) << (6 + value("bit_rate_scale"))
    buffer = (value("cpb_size_value_minus1[0]") + 1) << (4 + value("cpb_size_scale"))
    require((rate, buffer) == (MASTER_RATE, MASTER_BUFFER), "incorrect HEVC HRD rate or buffer")
    return dict(tier="High", level="5.1", bitRate=rate, bufferBits=buffer)


def check_packet_budget(config, packets, time_base, fps):
    """Check a constant-rate bucket against MP4 sample bytes in decode order."""
    require(config and len(config) >= 23 and config[0] == 1 and
            (config[1] & 63, config[12]) == (34, 153), "unexpected hvcC profile, tier or level")
    require(packets and packets[0][0] is not None, "missing first DTS")
    start = packets[0][0]
    sizes = [8 * size for _, size in packets]
    # Express demand in bits times frames/second. Each step relieves one
    # frame interval of demand before the next access unit arrives.
    demand = peak = second = peak_second = 0
    for i, (timestamp, _) in enumerate(packets):
        require(timestamp is not None and (timestamp - start) * time_base * fps == i,
                "irregular video decode timestamps")
        demand = max(0, demand - MASTER_RATE) + sizes[i] * fps
        peak = max(peak, demand)
        second += sizes[i] - (sizes[i - fps] if i >= fps else 0)
        peak_second = max(peak_second, second)
    require(peak <= MASTER_BUFFER * fps, "sample burst exceeds the film buffer budget")
    return dict(peakDemandBits=(peak + fps - 1) // fps, peakSecondBits=peak_second,
                largestSampleBits=max(sizes), videoBits=sum(sizes))


def read_headers(ffmpeg, path, hdr, levels, *, rate_info=None):
    # Inspect the extradata and first packet directly. Stream-level colour
    # attributes alone may be inherited from the container or the decoder.
    cmd = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "info", "-i", path,
           "-map", "0:v:0", "-frames:v", "1", "-c:v", "copy",
           "-bsf:v", "trace_headers", "-f", "null", "-"]
    trace = subprocess.run(cmd, check=True, capture_output=True).stderr.decode(errors="replace")
    values = {}
    for line in trace.splitlines():
        if "[trace_headers" not in line:
            continue
        field = re.search(r"\]\s+\d+\s+(\S+)\s+[01]+\s+=\s+(\d+)$", line)
        if field:
            values.setdefault(field[1], set()).add(int(field[2]))

    def value(name):
        seen = values.get(name, set())
        require(len(seen) == 1, f"missing or conflicting bitstream field {name}: {seen}")
        return next(iter(seen))

    vui = tuple(value(k) for k in ("colour_primaries", "transfer_characteristics",
                                  "matrix_coefficients", "video_full_range_flag"))
    require(value("chroma_format_idc") == 1, "expected 4:2:0")
    for plane in ("luma", "chroma"):
        require(value(f"bit_depth_{plane}_minus8") == (2 if hdr else 0), "wrong SPS bit depth")
    sei = {}
    if hdr:
        if rate_info is not None:
            rate_info.update(high_tier(value))
        for k, v in DISPLAY_SEI.items():
            require(value(k) == v, f"incorrect mastering display {k}")
        for field in ("top", "bottom"):
            require(value(f"chroma_sample_loc_type_{field}_field") == 2, "expected top-left chroma")
        sei = dict(MaxCLL=value("max_content_light_level"),
                   MaxFALL=value("max_pic_average_light_level"))
        require(0 < sei["MaxFALL"] <= sei["MaxCLL"] <= 1000, f"invalid HDR levels {sei}")
        if levels is not None:
            require(all(levels[k] == v for k, v in sei.items()), f"SEI mismatch {sei} vs {levels}")
    return vui, sei


def audit(ffmpeg, path, width, height, frames, fps, hdr, levels=None, threads=8):
    sample_type = b"hvc1" if hdr else b"avc1"
    expected = (9, 16, 9, 0) if hdr else (1, 1, 1, 0)
    nclx = read_nclx(path, sample_type)
    require(nclx == expected, f"MP4 colr/nclx {nclx} vs expected {expected}")
    rate_info = {} if hdr and (width, height, fps) == (3840, 2160, 60) else None
    vui, sei = read_headers(ffmpeg, path, hdr, levels, rate_info=rate_info)
    require(vui == expected, f"SPS/VUI {vui} vs expected {expected}")
    duration = Fraction(frames, fps)
    with av.open(str(path)) as c:
        require(len(c.streams) == 2 and len(c.streams.video) == len(c.streams.audio) == 1,
                "expected one video and one audio track")
        v, a = c.streams.video[0], c.streams.audio[0]
        require((v.width, v.height, v.average_rate, v.frames) == (width, height, fps, frames),
                f"actual video {v.width}x{v.height}, {v.average_rate} fps, {v.frames} frames")
        require(v.profile == ("Main 10" if hdr else "High"), f"unexpected profile {v.profile}")
        require(v.pix_fmt == ("yuv420p10le" if hdr else "yuv420p"), f"unexpected {v.pix_fmt}")
        require((a.codec_context.name, a.rate, a.channels) == ("aac", 48000, 2),
                "expected stereo AAC at 48000 Hz")
        for s in (v, a):
            require(s.start_time == 0 and s.duration * s.time_base == duration,
                    f"unexpected {s.type} start or duration {s.start_time}, {s.duration * s.time_base}")
        video_pts, samples = [], []
        audio_end = 0
        for packet in c.demux():
            if packet.pts is None:
                continue
            if packet.stream.index == v.index:
                video_pts.append(packet.pts)
                samples.append((packet.dts, packet.size))
            elif packet.pts >= 0:  # AAC encoder delay has a negative timestamp.
                require(audio_end == packet.pts, f"audio discontinuity at {packet.pts}")
                audio_end += packet.duration
        require(len(video_pts) == frames and all(pts * v.time_base * fps == i
                for i, pts in enumerate(sorted(video_pts))), "missing or duplicate presentation time")
        require(audio_end * a.time_base == duration, "audio packet duration mismatch")
        if rate_info is not None:
            rate_info.update(check_packet_budget(v.codec_context.extradata, samples, v.time_base, fps))
        profile = v.profile

    # Strict software decode includes both tracks and checks actual frame count.
    cmd = [ffmpeg, "-nostdin", "-v", "error", "-xerror", "-err_detect", "explode",
           "-threads", str(threads), "-i", path, "-map", "0:v:0", "-map", "0:a:0",
           "-fps_mode", "passthrough", "-progress", "pipe:1", "-f", "null", "-"]
    progress = subprocess.run(cmd, stdout=subprocess.PIPE, check=True).stdout
    counts = re.findall(rb"frame=\s*(\d+)", progress)
    require(counts and int(counts[-1]) == frames, "decoded frame count mismatch")
    return dict(file=path.name, sha256=sha256(path), bytes=path.stat().st_size,
                video=sample_type.decode(), profile=profile, width=width, height=height,
                fps=fps, frames=frames, audioSamples=int(duration * 48000),
                nclx=nclx, vui=vui, sei=sei, masteringDisplay=DISPLAY if hdr else None,
                fullDecode=True, **({"hevcRate": rate_info} if rate_info is not None else {}))
