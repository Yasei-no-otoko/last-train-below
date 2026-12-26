# SPDX-License-Identifier: MIT
"""SDR display transform, editorial graphics and split-screen layouts for the film."""
from functools import lru_cache
from math import cos, pi

import cv2
from numba import njit
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from capture import HEIGHT, ROOT, WIDTH, WORK


NAVY = "#03121b"
AMBER = "#ffb951"
CREAM = "#ffefd1"
TEAL = "#79e1dc"
TOP, END = 136, 982
CENTER = WIDTH // 2
FONTS = ROOT / "third_party/barlow"
CHAPTERS = (
    ("AMBIENT OCCLUSION", "CORTAO"),
    ("ORDER-INDEPENDENT TRANSPARENCY", "Synthetic test mesh"),
    ("WATER CAUSTICS", "Four receiver depths"),
)


# Curve from web/shaders/display.wgsl. The input is already linear Rec.709.
# The scaling of all three components depends only on the largest. Tabulate
# the gain once for every positive, finite binary16 peak. Below the shoulder
# the transfer can also be cached directly, avoiding three powers per pixel.
LINEAR = np.arange(0x7C00, dtype="<u2").view("<f2").astype(np.float64)
MASK = (np.minimum(LINEAR, 1) * 255 + 0.5).astype(np.uint8)
GAMMA = (np.where(LINEAR <= 0.0031308, 12.92 * LINEAR,
                  1.055 * LINEAR ** (1 / 2.4) - 0.055).clip(0, 1) * 255 + 0.5).astype(np.uint8)
PEAK = LINEAR.copy()
for knee, ceiling in ((1, 1000 / 203), (0.4, 1)):
    d = ceiling - knee
    PEAK = np.where(PEAK <= knee, PEAK, knee - d * np.expm1(np.minimum(0, knee - PEAK) / d))
GAIN = PEAK / np.maximum(1.0e-8, LINEAR)


@njit(inline="always")
def _srgb(x):
    y = x * 12.92 if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055
    return int(255 * y + 0.5)


@njit(nogil=True)
def display(raw, visibility=False):
    """Read RGBA16F as unsigned words, return OpenCV's BGR channel order."""
    out = np.empty((raw.shape[0], raw.shape[1], 3), dtype=np.uint8)
    for row in range(raw.shape[0]):
        for x in range(raw.shape[1]):
            r, g, b = raw[row, x, 0], raw[row, x, 1], raw[row, x, 2]
            if max(r & 0x7FFF, g & 0x7FFF, b & 0x7FFF) >= 0x7C00:
                raise ValueError("Non-finite scene capture")
            r = r if r < 0x8000 else 0
            g = g if g < 0x8000 else 0
            b = b if b < 0x8000 else 0
            peak = max(r, g, b)
            if visibility:
                if r != b or r != g or LINEAR[peak] > 1:
                    raise ValueError("Expected a scalar visibility mask")
                out[row, x, 0] = out[row, x, 1] = out[row, x, 2] = MASK[peak]
            elif LINEAR[peak] <= 0.4:
                out[row, x, 0], out[row, x, 1], out[row, x, 2] = GAMMA[b], GAMMA[g], GAMMA[r]
            else:
                gain = GAIN[peak]
                out[row, x, 0] = _srgb(LINEAR[b] * gain)
                out[row, x, 1] = _srgb(LINEAR[g] * gain)
                out[row, x, 2] = _srgb(LINEAR[r] * gain)
    return out


def bgr(hex_color):
    return tuple(bytes.fromhex(hex_color[1:])[::-1])


@lru_cache
def font(size, condensed):
    family = "BarlowCondensed-SemiBold" if condensed else "Barlow-Bold"
    return ImageFont.truetype(str(FONTS / (family + ".ttf")), size * 2)


def write(draw, text, x, y, size, color=CREAM, condensed=False, right=False, track=0):
    """Position by the centre of capital letters for consistent label baselines."""
    face = font(size, condensed)
    cap = face.getbbox("H", anchor="ls")[1]
    y = round(y * 2 - cap / 2)
    extent = draw.textlength(text, font=face) + 2 * track * (len(text) - 1)
    x = x * 2 - (extent if right else 0)
    if track == 0:
        draw.text((x, y), text, color, font=face, anchor="ls")
    else:
        for i, c in enumerate(text):
            draw.text((x, y), c, color, font=face, anchor="ls")
            x += face.getlength(text[i:i+2]) - face.getlength(text[i+1:i+2]) + 2 * track
    return extent / 2


def mark(image, x, y, size):
    icon = Image.open(WORK / "sources/mark.ico").convert("RGBA")
    icon = icon.resize((size * 2, size * 2), Image.Resampling.LANCZOS)
    image.paste(icon, (x * 2, y * 2), icon)


def raster(image):
    size = image.width // 2, image.height // 2
    small = image.resize(size, Image.Resampling.LANCZOS)
    return cv2.cvtColor(np.asarray(small), cv2.COLOR_RGB2BGR)


@lru_cache
def header(chapter):
    image = Image.new("RGB", (WIDTH * 2, TOP * 2), NAVY)
    d = ImageDraw.Draw(image)
    title, note = CHAPTERS[chapter - 1]
    d.rounded_rectangle((144, 62, 306, 210), radius=5, fill=AMBER)
    number = f"{chapter:02d}"
    number_width = font(53, True).getlength(number) / 2
    write(d, number, 112.5 - number_width / 2, 68, 53, NAVY, True)
    title_width = write(d, title, 184, 68, 61, condensed=True)
    x = round(184 + title_width + 32)
    d.rectangle((x * 2, 98, x * 2 + 3, 174), fill="#32616a")
    note_width = write(d, note, x + 32, 68, 36, TEAL)
    right_width = write(d, "LAST TRAIN BELOW", 1848, 68, 37, CREAM, True, True, 1.5)
    if x + 32 + note_width > 1848 - right_width - 132:
        raise ValueError("Header title overlaps branding")
    mark(image, round(1848 - right_width - 86), 32, 72)
    return raster(image)


@lru_cache
def footer(left, right):
    image = Image.new("RGB", (WIDTH * 2, (HEIGHT - END) * 2), NAVY)
    d = ImageDraw.Draw(image)
    write(d, left, 72, 49, 43, AMBER)
    write(d, right, 1848, 49, 43, TEAL, right=True)
    return raster(image)


@lru_cache
def lockup(note):
    # A pre-multiplied overlay is applied only to the bookends.
    h = 480
    canvas = Image.new("RGBA", (WIDTH * 2, h * 2))
    d = ImageDraw.Draw(canvas)
    mark(canvas, 84, 242, 156)
    write(d, "LAST TRAIN BELOW", 270, 293, 118, CREAM, True, track=1.5)
    write(d, note, 273, 380, 34, AMBER, track=3.2)
    layer = np.asarray(canvas.resize((WIDTH, h), Image.Resampling.LANCZOS)).astype("f")
    alpha = layer[:, :, 3:4] / 255
    fade = np.linspace(0, 1, h, dtype="f")[:, None, None]
    fade = (fade * fade * (3 - 2 * fade)) * 0.94
    base = np.asarray(bgr(NAVY), dtype="f")
    return (1 - alpha) * (1 - fade), layer[:, :, 2::-1] * alpha + base * (1 - alpha) * fade


def bookend(picture, opening, api):
    backend = "DIRECT3D 12" if api == "dx12" else "VULKAN"
    note = "THREE RENDERING STUDIES" if opening else "RENDERED IN " + backend
    gain, color = lockup(note)
    area = picture[-len(gain):]
    area[:] = area * gain + color + 0.5
    return picture


def sweep(i, last, start, finish):
    """Integer-pixel, eased wipe. Both inputs always retain their original time."""
    u = max(0.0, min(1.0, i / last))
    return round(start + (finish - start) * (0.5 - 0.5 * cos(pi * u)))


def split(chapter, left, right, a, b, x=CENTER):
    """Use aligned full frames for wipes and aligned 1:1 crops for pairs."""
    out = np.empty((HEIGHT, WIDTH, 3), dtype=np.uint8)
    out[:TOP] = header(chapter)
    out[END:] = footer(left, right)
    out[TOP:END, :x] = a[:, :x]
    out[TOP:END, x:] = b[:, -(WIDTH - x):]
    out[TOP:END, x-2:x+2] = bgr(CREAM)
    out[END:END+4, :x] = bgr(AMBER)
    out[END:END+4, x:] = bgr(TEAL)
    return out


def difference(a, b, multiplier):
    return cv2.convertScaleAbs(cv2.absdiff(a, b), alpha=multiplier)


def detail(image, x):
    return image[HEIGHT - (END - TOP):, x:x + CENTER]


def ambient(i, on, off, mask):
    if i < 90:
        return split(1, "CORTAO off", "CORTAO on", off[TOP:END], on[TOP:END],
                     sweep(i - 8, 76, 1510, 410))
    if i < 165:
        return split(1, "Visibility mask", "CORTAO on", mask[TOP:END], on[TOP:END],
                     sweep(i - 90, 64, 410, 1180))
    a, b = detail(off, 420), detail(on, 420)
    return split(1, "Absolute difference ×6", "CORTAO on", difference(a, b, 6), b)


def transparency(picture):
    # Replace only the headings, footer and centre rule on the lossless OIT reel.
    content = picture[TOP:END]
    return split(2, "Triangle draw order", "Per-pixel depth order", content, content)


def caustics(i, earlier, snell):
    a, b = earlier[TOP:END], snell[TOP:END]
    if i < 90:
        return split(3, "Curvature estimate", "Snell refraction", a, b,
                     sweep(i - 4, 80, 1440, 310))
    a, b = detail(earlier, 0), detail(snell, 0)
    if i < 210:
        return split(3, "Curvature estimate", "Snell refraction", a, b)
    return split(3, "Absolute difference ×3", "Snell refraction", difference(a, b, 3), b)
