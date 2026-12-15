#!/usr/bin/env python3
"""Draw the launcher's UI art: rounded 9-patch surfaces, small icons and weather pictures.

Roku has no rounded rectangles or blur, so every rounded surface is a white
9-patch PNG that the app tints with blendColor. Run once after changing a shape:

    python3 scripts/make_ui_art.py

Needs Pillow (pip3 install pillow). Writes into images/ui/.
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parents[1] / "images" / "ui"
SS = 4  # supersampling for smooth edges


def smooth(draw_fn, size):
    """Draw at SS x size, then shrink, for anti-aliased shapes."""
    w, h = size
    big = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(big), SS)
    return big.resize((w, h), Image.LANCZOS)


def nine_patch(img: Image.Image, inset: int, name: str):
    """Add the 1px 9-patch border; the middle pixel row and column stretch."""
    w, h = img.size
    assert w - 2 * inset >= 1 and h - 2 * inset >= 1, f"{name}: no stretch region"
    out = Image.new("RGBA", (w + 2, h + 2), (0, 0, 0, 0))
    out.paste(img, (1, 1))
    px = out.load()
    for x in range(1 + inset, 1 + w - inset):
        px[x, 0] = (0, 0, 0, 255)
    for y in range(1 + inset, 1 + h - inset):
        px[0, y] = (0, 0, 0, 255)
    out.save(OUT / f"{name}.9.png")


def rounded(radius, stroke=0):
    size = radius * 2 + 4

    def draw(d, s):
        box = [0, 0, size * s - 1, size * s - 1]
        if stroke:
            d.rounded_rectangle(box, radius=radius * s, outline=(255, 255, 255, 255), width=round(stroke * s))
        else:
            d.rounded_rectangle(box, radius=radius * s, fill=(255, 255, 255, 255))
    return smooth(draw, (size, size))


def shadow(radius, spread):
    size = radius * 2 + 4 + spread * 2
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle([spread, spread, size - spread - 1, size - spread - 1],
                                          radius=radius, fill=(0, 0, 0, 255))
    return img.filter(ImageFilter.GaussianBlur(spread / 2.2)), radius + spread


def icon(name, draw_fn, size=64):
    smooth(draw_fn, (size, size)).save(OUT / f"{name}.png")


W = (255, 255, 255, 255)


def ic_music(d, s):
    d.ellipse([10 * s, 40 * s, 28 * s, 56 * s], fill=W)
    d.ellipse([36 * s, 34 * s, 54 * s, 50 * s], fill=W)
    d.rectangle([24 * s, 12 * s, 28 * s, 48 * s], fill=W)
    d.rectangle([50 * s, 6 * s, 54 * s, 42 * s], fill=W)
    d.polygon([(24 * s, 12 * s), (54 * s, 6 * s), (54 * s, 16 * s), (24 * s, 22 * s)], fill=W)


def ic_dash(d, s):
    for x, y in ((6, 6), (35, 6), (6, 35), (35, 35)):
        d.rounded_rectangle([x * s, y * s, (x + 23) * s, (y + 23) * s], radius=5 * s, fill=W)


def ic_dot(d, s):
    d.ellipse([0, 0, 32 * s - 1, 32 * s - 1], fill=W)


# ---------- colour weather icons (128 px, drawn to read at 36-88 px on dark glass) ----------

SUN, MOON, RAIN, BOLT = (255, 204, 2, 255), (255, 226, 138, 255), (100, 210, 255, 255), (255, 214, 10, 255)


def puff(d, s, ox=0, oy=0, k=1.0, fill=W):
    """A soft cloud about 100 x 60 units, with its left edge at ox and its base at oy + 60."""
    def box(x1, y1, x2, y2):
        return [(ox + x1 * k) * s, (oy + y1 * k) * s, (ox + x2 * k) * s, (oy + y2 * k) * s]
    d.ellipse(box(0, 24, 38, 60), fill=fill)
    d.ellipse(box(20, 0, 68, 48), fill=fill)
    d.ellipse(box(52, 16, 100, 60), fill=fill)
    d.rounded_rectangle(box(16, 30, 84, 60), radius=10 * k * s, fill=fill)


def sun(d, s, cx, cy, r, rays=True):
    d.ellipse([(cx - r) * s, (cy - r) * s, (cx + r) * s, (cy + r) * s], fill=SUN)
    if rays:
        for n in range(8):
            a = n * math.pi / 4
            p = [(cx + q * math.cos(a), cy + q * math.sin(a)) for q in (r * 1.42, r * 1.92)]
            w = r * 0.26
            d.line([(x * s, y * s) for x, y in p], fill=SUN, width=int(w * s))
            for x, y in p:
                d.ellipse([(x - w / 2) * s, (y - w / 2) * s, (x + w / 2) * s, (y + w / 2) * s], fill=SUN)


def crescent(size, cx, cy, r):
    """Drawn on its own layer, because the bite has to cut through to transparent."""
    big = Image.new("L", (size * SS, size * SS), 0)
    d = ImageDraw.Draw(big)
    d.ellipse([(cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS], fill=255)
    bx, by, br = cx + r * 0.52, cy - r * 0.42, r * 0.92
    d.ellipse([(bx - br) * SS, (by - br) * SS, (bx + br) * SS, (by + br) * SS], fill=0)
    out = Image.new("RGBA", (size, size), MOON[:3] + (0,))
    out.putalpha(big.resize((size, size), Image.LANCZOS))
    return out


def drops(d, s, xs, y1, y2, slant=6, fill=RAIN, width=7):
    for x in xs:
        d.line([(x * s, y1 * s), ((x - slant) * s, y2 * s)], fill=fill, width=width * s)
        for px, py in ((x, y1), (x - slant, y2)):
            d.ellipse([(px - width / 2) * s, (py - width / 2) * s, (px + width / 2) * s, (py + width / 2) * s], fill=fill)


def weather_icons():
    n = 128
    grey = (224, 230, 238, 255)

    def wet(d, s):
        puff(d, s, 14, 14, fill=grey)
        drops(d, s, (42, 66, 90), 88, 110)

    def snow(d, s):
        puff(d, s, 14, 14, fill=grey)
        for x, y in ((38, 92), (64, 104), (90, 92), (51, 116), (78, 118)):
            d.ellipse([(x - 5) * s, (y - 5) * s, (x + 5) * s, (y + 5) * s], fill=W)

    def storm(d, s):
        puff(d, s, 14, 12, fill=(190, 200, 214, 255))
        d.polygon([(x * s, y * s) for x, y in ((72, 76), (48, 102), (63, 102), (54, 124), (84, 94), (68, 94), (80, 76))], fill=BOLT)
        drops(d, s, (38, 100), 88, 106)

    def fog(d, s):
        puff(d, s, 14, 8, fill=grey)
        for y, x1, x2 in ((84, 22, 106), (100, 34, 94), (116, 22, 106)):
            d.rounded_rectangle([x1 * s, (y - 4) * s, x2 * s, (y + 4) * s], radius=4 * s, fill=(176, 188, 204, 255))

    def partly(d, s):
        sun(d, s, 82, 44, 21)
        puff(d, s, 12, 46, 0.94)

    art = {"sun": smooth(lambda d, s: sun(d, s, 64, 64, 28), (n, n)), "cloud": smooth(lambda d, s: puff(d, s, 14, 34), (n, n)),
           "partly": smooth(partly, (n, n)), "rain": smooth(wet, (n, n)), "snow": smooth(snow, (n, n)),
           "storm": smooth(storm, (n, n)), "fog": smooth(fog, (n, n)), "moon": crescent(n, 64, 64, 42)}
    night = crescent(n, 84, 46, 32)
    night.alpha_composite(smooth(lambda d, s: puff(d, s, 12, 46, 0.94), (n, n)))
    art["partly-night"] = night
    for name, img in art.items():
        img.save(OUT / f"wx_{name}.png")


def meter():
    """Fear & Greed bar: red through yellow to green, with round ends."""
    w, h = 384, 12
    stops = [(0.0, (255, 69, 58)), (0.35, (255, 159, 10)), (0.55, (255, 214, 10)), (1.0, (48, 209, 88))]
    strip = Image.new("RGBA", (w, 1))
    for x in range(w):
        t = x / (w - 1)
        for (a, ca), (b, cb) in zip(stops, stops[1:]):
            if a <= t <= b:
                k = (t - a) / (b - a)
                strip.putpixel((x, 0), tuple(round(p + (q - p) * k) for p, q in zip(ca, cb)) + (255,))
                break
    img = strip.resize((w, h))
    img.putalpha(smooth(lambda d, s: d.rounded_rectangle([0, 0, w * s - 1, h * s - 1], radius=h * s / 2, fill=W), (w, h)).getchannel("A"))
    img.save(OUT / "meter.png")


def top_fade():
    """Deep blue along the top edge: the clock stays readable over a bright sky, and it still looks like sky."""
    h = 96
    img = Image.new("RGBA", (4, h), (0, 0, 0, 0))
    for y in range(h):
        k = 1 - y / (h - 1)
        for x in range(4):
            img.putpixel((x, y), (34, 58, 98, round(190 * k * k * (3 - 2 * k))))
    img.save(OUT / "fade.png")


def ic_reset(d, s):
    """A circular arrow: when an allowance refills."""
    d.arc([9 * s, 9 * s, 55 * s, 55 * s], 0, 290, fill=W, width=round(8 * s))
    d.polygon([(36 * s, 0), (36 * s, 26 * s), (56 * s, 13 * s)], fill=W)


def ic_gear(d, s):
    for n in range(8):
        a = n * math.pi / 4
        x, y = 32 + 23 * math.cos(a), 32 + 23 * math.sin(a)
        d.ellipse([(x - 6) * s, (y - 6) * s, (x + 6) * s, (y + 6) * s], fill=W)
    d.ellipse([10 * s, 10 * s, 54 * s, 54 * s], fill=W)
    d.ellipse([22 * s, 22 * s, 42 * s, 42 * s], fill=(0, 0, 0, 0))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    # inset = corner size: everything from the corner inward stays fixed and only
    # the 1-2 middle pixels stretch. Each image is 2 * radius + 4 pixels wide.
    nine_patch(rounded(20), 21, "r20")           # cards, menu rows, tiles
    nine_patch(rounded(32), 33, "r32")           # big sheets and the overlay
    # Corners match the frosted cards that scripts/make_skyline.py bakes into the video.
    nine_patch(rounded(36), 37, "r36")           # dashboard cards when there is no video behind them
    nine_patch(rounded(36, stroke=1.5), 37, "edge36")   # the thin light edge on glass
    nine_patch(rounded(44), 45, "r44")           # Home's app tray
    nine_patch(rounded(44, stroke=1.5), 45, "edge44")
    nine_patch(rounded(4), 5, "bar")             # 8px odds bars
    nine_patch(rounded(28), 29, "pill")          # 56px-high pills
    nine_patch(rounded(18), 19, "chip")          # 36px-high chips and switch tracks
    img, corner = shadow(24, 26)
    nine_patch(img, corner + 1, "shadow")
    icon("dot", ic_dot, 32)
    for name, fn in [("music", ic_music), ("dash", ic_dash), ("gear", ic_gear), ("reset", ic_reset)]:
        icon("ic_" + name, fn)
    weather_icons()
    meter()
    top_fade()
    print("UI art written to", OUT)


if __name__ == "__main__":
    main()
