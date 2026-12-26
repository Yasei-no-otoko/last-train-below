#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build both physical sizes of the Windows player's monochrome Barlow atlas."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "third_party/barlow"
SCALE = 8
W, H = 400, 256


def atlas():
    mask = Image.new("L", (W * SCALE, H * SCALE))
    draw = ImageDraw.Draw(mask)

    def label(text, x, y, size, tracking, *, bold=False, fit=None):
        face = "Barlow-Bold.ttf" if bold else "BarlowCondensed-SemiBold.ttf"
        font = ImageFont.truetype(
            str(FONTS / face), round(size * SCALE), layout_engine=ImageFont.Layout.BASIC
        )
        advance = [font.getlength(c) for c in text]
        gap = (fit * SCALE - sum(advance)) / (len(text) - 1) if fit else tracking * SCALE
        width = sum(advance) + gap * (len(text) - 1)
        cursor = x * SCALE - width / 2
        baseline = round(y * SCALE - font.getbbox("H", anchor="ls")[1] / 2)
        assert cursor > 0 and cursor + width < W * SCALE
        for c, step in zip(text, advance):
            draw.text((round(cursor), baseline), c, font=font, fill=255, anchor="ls")
            cursor += step + gap

    # The two opening prompts share a baseline and the same advance.
    label("01", 23, 16, 16, 0.35, bold=True)
    label("HOLD SPACE TO OPEN THE DOORS", 240, 16, 22, 0, fit=298)
    label("TRY AGAIN  ·  KEEP HOLDING SPACE", 240, 48, 22, 0, fit=298)
    for y, last in ((80, "SOUND"), (112, "UNMUTE"), (192, "EXIT")):
        end = y == 192
        for key, x in (("R" if end else "S", 66), ("F", 178), ("ESC" if end else "M", 275)):
            label(key, x, y, 14, 0.55, bold=True)
        for name, x in (("REPLAY" if end else "ROUTE", 113), ("FILM", 217), (last, 326)):
            label(name, x, y, 15, 1.35)
    label("LAST TRAIN BELOW", 200, 152, 31, 3.0, bold=True)

    # The small seal above the title repeats the two meeting silhouettes.
    for flip in (False, True):

        def point(x, y):
            return ((400 - x if flip else x) * SCALE, y * SCALE)

        draw.polygon(
            [
                point(x, y)
                for x, y in (
                    (161, 217),
                    (171, 222),
                    (178, 219),
                    (181, 214),
                    (184, 218),
                    (189, 218),
                    (195, 220),
                    (199, 224),
                    (194, 228),
                    (186, 230),
                    (181, 229),
                    (178, 233),
                    (175, 228),
                    (171, 226),
                    (161, 231),
                    (165, 224),
                )
            ],
            fill=255,
        )
        x, y = point(192, 223)
        draw.ellipse((x - SCALE, y - SCALE, x + SCALE, y + SCALE), fill=0)

    result = Image.new("L", (1280, 512))
    for factor, offset in ((1, 0), (2, 448)):
        result.paste(mask.resize((W * factor, H * factor), Image.Resampling.LANCZOS), (offset, 0))
    return result


if __name__ == "__main__":
    (ROOT / "native/hud.bin").write_bytes(atlas().tobytes())
