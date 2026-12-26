"""Verify timing, decoded content and draw-order comparison for the short study."""
import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import struct

import av
import cv2
import numpy as np


def luma(frame):
    plane = frame.planes[0]
    raw = np.frombuffer(plane, dtype=np.uint8).reshape(frame.height, plane.line_size)
    return cv2.resize(raw[:, :frame.width], (480, 270), interpolation=cv2.INTER_AREA)


def reference(png):
    image = cv2.imread(str(png), cv2.IMREAD_COLOR)
    if image is None or image.shape != (1080, 1920, 3):
        raise RuntimeError("Missing or invalid lossless plate " + str(png))
    small = cv2.resize(image, (480, 270), interpolation=cv2.INTER_AREA)
    # Limited-range BT.709 luma of the RGB plate. Coefficients are B, G, R.
    return 16.0 + np.dot(small, [0.0722, 0.7152, 0.2126]) * (219.0/255.0)


def check_colors(filename):
    # The generated MP4 has one H.264 video track. Inspect colr and then
    # decode the elementary stream without inheriting any container colours.
    data = filename.read_bytes()
    marker = b"\x00\x00\x00\x13colrnclx"
    assert data.count(marker) == 1, "Expected one 19-byte nclx colour box"
    offset = data.index(marker) + len(marker)
    mp4 = struct.unpack_from(">3HB", data, offset)
    assert mp4 == (1, 1, 1, 0), mp4
    with av.open(str(filename)) as container:
        video = container.streams.video[0]
        decoder = av.CodecContext.create("h264", "r")
        decoder.extradata = video.codec_context.extradata
        decoder.open()
        for packet in container.demux(video):
            pictures = decoder.decode(packet)
            if pictures:
                first = pictures[0]
                vui = (first.color_primaries, first.color_trc, first.colorspace, first.color_range)
                # FFmpeg reports the MPEG limited-range enum as 1.
                assert vui == (1, 1, 1, 1), vui
                return {"mp4_nclx": mp4[:3], "h264_vui": vui[:3], "both_limited_range": True}
    raise RuntimeError("H.264 stream produced no frame")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--api", choices=("dx12", "vulkan"), default="dx12")
    args = parser.parse_args()
    cv2.setNumThreads(2)
    filename = args.folder / "Last-Train-Below-Transparency-1080p30.mp4"
    colors = check_colors(filename)
    stats = json.loads((args.folder/(args.api+"-all.json")).read_text(encoding="utf8"))
    assert [s["frame"] for s in stats] == list(range(240))
    assert all(s["rounds"] == max(1, (s["layers"]+7)//8) for s in stats)
    frames = []
    with av.open(str(filename)) as container:
        video = container.streams.video[0]
        codec = video.codec_context
        assert codec.name == "h264" and codec.format.name == "yuv420p"
        assert (codec.width, codec.height) == (1920, 1080)
        assert video.average_rate == 30 and video.duration * video.time_base == 8
        assert (codec.color_primaries, codec.color_trc, codec.colorspace, codec.color_range) == (1, 1, 1, 1)
        for i, frame in enumerate(container.decode(video)):
            assert frame.pts * frame.time_base == Fraction(i, 30)
            frames.append(luma(frame))
    assert len(frames) == 240
    # Exclude captions when measuring motion. A repeated image or a dropped
    # source frame cannot pass the neighbour comparison and continuity checks.
    crop = np.s_[37:239, :]
    motion = [float(np.mean(cv2.absdiff(a[crop], b[crop]))) for a, b in zip(frames, frames[1:])]
    relative = [m / max(1e-6, float(np.median(motion[max(0, i-4):i+5])))
                for i, m in enumerate(motion)]
    compare = []
    errors = []
    caption_errors = []
    for i, y in enumerate(frames):
        source = reference(args.folder / "frames" / f"{i:04d}.png")
        nearest = min((float(abs(frames[k][crop]-source[crop]).mean()), k)
                      for k in range(max(i-1, 0), min(i+2, 240)))
        assert nearest[1] == i, f"Decoded frame {nearest[1]} nearest to source frame {i}"
        errors.append(nearest[0])
        caption_errors.append(float(abs(y[:32]-source[:32]).mean()))
        compare.append(float(cv2.absdiff(y[37:239, 5:235], y[37:239, 245:475]).mean()))
    report = {
        "file": filename.name, "sha256": hashlib.sha256(filename.read_bytes()).hexdigest(),
        "codec": "H.264 yuv420p BT.709 limited", "size": [1920, 1080],
        **colors,
        "frames": len(frames), "fps": 30, "duration_seconds": 8,
        "all_pts_exact": True, "all_source_frames_matched": True,
        "mesh_triangles": 430080, "samples_per_pixel": 4, "backend": args.api,
        "max_layers": max(s["layers"] for s in stats),
        "replayed_frames": sum(s["rounds"] > 1 for s in stats),
        "max_rounds": max(s["rounds"] for s in stats),
        "max_quarter_size_luma_mae": max(errors),
        "max_quarter_size_header_luma_mae": max(caption_errors),
        "adjacent_frame_luma_mae_range": [min(motion), max(motion)],
        "motion_to_local_median_range": [min(relative), max(relative)],
        "peak_panel_difference_frame": int(np.argmax(compare)),
    }
    print(json.dumps(report, indent=2))
    assert min(motion) > 0.01 and min(relative) > 0.4 and max(relative) < 1.8
    assert max(errors) < 2.5 and max(caption_errors) < 2.5
    (args.folder/"audit.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")


if __name__ == "__main__":
    main()
