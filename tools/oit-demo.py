"""Render the eight-second transparency comparison with the player render graph."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/oit-demo"
WIDTH, HEIGHT, FRAMES, FPS = 1920, 1080, 240, 30


def build_shaders(dxc, shaderc):
    BUILD.mkdir(parents=True, exist_ok=True)
    source = BUILD / "knot.wgsl"
    source.write_text("\n".join((ROOT / p).read_text(encoding="utf8") for p in
        ("web/shaders/oit.wgsl", "tests/oit-demo.wgsl", "web/shaders/accumulate.wgsl")),
        encoding="utf8")
    entries = subprocess.check_output([shaderc, source, BUILD, "knotVS", "unsortedPS",
                                       "knotCS", "filmAccumulate"], text=True)
    for line in entries.splitlines():
        name, stage, symbol = line.split()
        subprocess.run([dxc, "-E", symbol, "-T", stage+"_6_6", "-HV", "2018", "-O3",
                        "-Wno-conversion", "-Wno-parentheses-equality", "-Fo",
                        BUILD/(name+".dxil"), BUILD/(name+".hlsl")], check=True)
    for ext, flags in (("dxil", []), ("spv", ["-spirv", "-fspv-target-env=vulkan1.2",
                              "-fspv-extension=SPV_EXT_fragment_shader_interlock"])):
        subprocess.run([dxc, "-E", "OitInsertPS", "-T", "ps_6_6", "-HV", "2018", "-O3",
                        *flags, "-Fo", BUILD/("OitInsertPS."+ext), ROOT/"native/oit.hlsl"], check=True)


def capture(args, frames, raw):
    process = subprocess.run([args.player, args.api, BUILD, raw, *map(str, frames)],
                             text=True, stdout=subprocess.PIPE, check=True)
    stats = []
    for line in process.stdout.splitlines():
        frame, peak, rounds, overflow, ms = line.split()
        stats.append(dict(frame=int(frame), layers=int(peak), rounds=int(rounds),
                          overflow_pixels=int(overflow), gpu_ms=float(ms)))
    if len(stats) != len(frames):
        raise RuntimeError("Incomplete frame statistics")
    name = "all" if len(stats) == FRAMES else f"{frames[0]:04d}-{frames[-1]:04d}"
    (args.out/f"{args.api}-{name}.json").write_text(json.dumps(stats, indent=2), encoding="utf8")
    print(f"Captured {len(stats)} frames, peak depth {max(s['layers'] for s in stats)}, "
          f"{max(s['rounds'] for s in stats)} rounds", flush=True)


def labels(api):
    # Render typography at 2x before downsampling. Only system fonts are used.
    fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    canvas = Image.new("RGBA", (WIDTH*2, HEIGHT*2))
    draw = ImageDraw.Draw(canvas)

    def label(x, y, text, size, font, fill, anchor="ls"):
        face = ImageFont.truetype(str(fonts / font), size*2)
        draw.text((2*x, 2*y), text, fill=fill, font=face, anchor=anchor)

    for dx, color, title, note in (
        (0, "#FCAC5F", "Draw order", "Triangles blend as they are drawn."),
        (960, "#55EDCE", "Depth order", "Each pixel sorts its layers from near to far."),
    ):
        draw.rectangle(((dx+58)*2, 83, (dx+61)*2, 229), fill=color)
        label(dx+82, 74, title, 47, "seguisb.ttf", "#F1F4F5")
        label(dx+83, 114, note, 24, "segoeui.ttf", "#AEB7BE")
    draw.line((1920, 80, 1920, 1940), width=2, fill="#3B4348")
    draw.line((116, 1976, 3724, 1976), width=2, fill="#30373D")
    label(57, 1044, "LAST TRAIN BELOW", 23, "seguisb.ttf", "#E8EBED")
    label(297, 1044, "Transparency study", 23, "segoeui.ttf", "#97A3A9")
    mode = "D3D12 ROV" if api == "dx12" else "VULKAN PIXEL INTERLOCK"
    label(1862, 1043, f"ONE MESH   /   430,080 TRIANGLES   /   4× AA   /   {mode}",
          21, "consola.ttf", "#AAB6BA", "rs")
    return canvas.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)


def smooth(x):
    x = np.clip(x, 0, 1)
    return x*x*(3-2*x)


def plate(raw, text):
    linear = np.fromfile(raw, "<f2").reshape(HEIGHT, WIDTH, 4)[:, :, :3].astype("f")
    if not np.isfinite(linear).all() or linear.min() < -0.001 or linear.max() < 0.25:
        raise RuntimeError(f"Invalid HDR pixels at {raw.name}")
    # Apply the same linear glare and shoulder to each panel. Avoid leakage
    # across the divider by using a separate pyramid on each side.
    for panel in (linear[:, :960], linear[:, 960:]):
        down = cv2.resize(panel, (240, 270), interpolation=cv2.INTER_AREA)
        hot = np.maximum(down - 0.42, 0)
        glow = cv2.GaussianBlur(hot, (0, 0), 2.2)*0.11 + cv2.GaussianBlur(hot, (0, 0), 8)*0.08
        panel += cv2.resize(glow, (960, 1080), interpolation=cv2.INTER_LINEAR)
    linear = 1-np.exp(-1.34*np.maximum(linear-0.001, 0))
    display = linear**(1/2.2)
    x = np.arange(WIDTH, dtype="f") + 0.5
    y = np.arange(HEIGHT, dtype="f") + 0.5
    mask = smooth((y-128)/38) * smooth((983-y)/35)
    divider = smooth((abs(x-960)-5)/8)
    display *= mask[:, None, None] * divider[None, :, None]
    picture = Image.fromarray(np.rint(255*display).astype("uint8"))
    picture.paste(text, mask=text.getchannel("A"))
    return picture


def encode(ffmpeg, out, png):
    if not ffmpeg:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    movie = out / "Last-Train-Below-Transparency-1080p30.mp4"
    if not all((png/f"{i:04d}.png").is_file() for i in range(FRAMES)):
        raise RuntimeError("The 240-frame PNG sequence is incomplete")
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-framerate", str(FPS),
        "-i", png/"%04d.png", "-frames:v", str(FRAMES), "-an", "-c:v", "libx264", "-crf", "14",
        "-preset", "slow", "-threads", "6", "-vf",
        "scale=out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd,format=yuv420p,"
        "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=limited",
        "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
        "-color_trc", "bt709", "-color_range", "tv", "-g", "60",
        "-x264-params", "colorprim=bt709:transfer=bt709:colormatrix=bt709:fullrange=off",
        "-movflags", "+faststart+write_colr",
        movie], check=True)
    subprocess.run([ffmpeg, "-v", "error", "-xerror", "-i", movie, "-f", "null", "-"], check=True)
    print(movie)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=BUILD/"output")
    p.add_argument("--player", type=Path, default=ROOT/"build/native/OitDemo.exe")
    p.add_argument("--shaderc", type=Path, default=ROOT/"build/shaderc/release/below-shaderc.exe")
    p.add_argument("--dxc", default=shutil.which("dxc"))
    p.add_argument("--ffmpeg", default=shutil.which("ffmpeg"))
    p.add_argument("--api", choices=["dx12", "vulkan"], default="dx12")
    p.add_argument("--frames", default="0,121", help="comma-separated frame indices or all")
    p.add_argument("--grade-only", action="store_true", help="reuse existing raw captures")
    p.add_argument("--encode-only", action="store_true", help="encode existing PNG sequence")
    args = p.parse_args()
    cv2.setNumThreads(3)
    raw, png = args.out/"raw", args.out/"frames"
    for d in (raw, png):
        d.mkdir(parents=True, exist_ok=True)
    frames = list(range(FRAMES)) if args.frames == "all" else list(map(int, args.frames.split(",")))
    if not frames or any(i < 0 or i >= FRAMES for i in frames):
        p.error("Frames must be in the range 0–239")
    if not args.encode_only:
        if not args.grade_only:
            if not args.dxc:
                p.error("Specify --dxc or place DXC on PATH")
            build_shaders(args.dxc, args.shaderc)
            capture(args, frames, raw)
        text = labels(args.api)
        for i in frames:
            img = plate(raw/f"{i:04d}.rgba16f", text)
            img.save(png/f"{i:04d}.png", compress_level=2)
            if len(frames) < 12 or i % 30 == 0:
                print("Graded", png/f"{i:04d}.png", flush=True)
    if args.frames == "all" or args.encode_only:
        encode(args.ffmpeg, args.out, png)


if __name__ == "__main__":
    main()
