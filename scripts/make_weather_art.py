#!/usr/bin/env python3
"""Draw the weather backgrounds and effect sprites for the launcher.

The art is generated instead of downloaded so every scene shares one skyline,
the package stays small, and the project owns the images.

The skylines are now real footage (scripts/make_skyline.py). What the launcher still uses
from here are the rain, snow and fog sprites, for when the video isn't available:

    python3 scripts/make_weather_art.py --sprites

"""

from __future__ import annotations

import argparse
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 1920, 1080
HORIZON = 715
OUT = Path(__file__).resolve().parent.parent / "images" / "weather"


# ---------------------------------------------------------------- colour helpers
def mix(a, b, t):
    return tuple(int(round(a[i] * (1 - t) + b[i] * t)) for i in range(3))


def three_stop(top, mid, bottom, height=H, width=W, stop=0.52):
    t = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
    a = np.array(top, dtype=np.float32)[None, None, :]
    m = np.array(mid, dtype=np.float32)[None, None, :]
    b = np.array(bottom, dtype=np.float32)[None, None, :]
    lower = a + (m - a) * np.clip(t / stop, 0, 1)
    upper = m + (b - m) * np.clip((t - stop) / (1 - stop), 0, 1)
    arr = np.where(t < stop, lower, upper)
    return np.repeat(arr, width, axis=1)


def vertical_gradient(top, bottom, height, width):
    t = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
    a = np.array(top, dtype=np.float32)[None, None, :]
    b = np.array(bottom, dtype=np.float32)[None, None, :]
    return np.repeat(a * (1 - t) + b * t, width, axis=1)


def glow_layer(center, radius, colour, strength, size=(W, H)):
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt((xx - center[0]) ** 2 + (yy - center[1]) ** 2) / radius
    a = np.clip(np.exp(-(d ** 2) * 2.4) * strength, 0, 1)
    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    rgb[:, :] = colour
    return Image.fromarray(np.dstack([rgb, (a * 255).astype(np.uint8)]), "RGBA")


def screen(base: Image.Image, layer: Image.Image) -> Image.Image:
    b = np.asarray(base.convert("RGB"), dtype=np.float32)
    l = np.asarray(layer.convert("RGB"), dtype=np.float32)
    a = np.asarray(layer.getchannel("A"), dtype=np.float32)[..., None] / 255.0
    out = 255 - (255 - b) * (255 - l * a) / 255.0
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")


def add_grain(img: Image.Image, amount=2.4, seed=1):
    rng = np.random.default_rng(seed)
    arr = np.asarray(img, dtype=np.float32)
    arr = np.clip(arr + rng.normal(0, amount, (H, W, 1)), 0, 255)
    return Image.fromarray(arr.astype(np.uint8), "RGB")


def vignette(img: Image.Image, strength=0.32):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx - W / 2) / (W / 2)
    ny = (yy - H / 2) / (H / 2)
    d = np.sqrt(nx ** 2 + ny ** 2) / math.sqrt(2)
    mask = np.clip((d - 0.40) / 0.60, 0, 1) ** 1.7 * strength
    arr = np.asarray(img, dtype=np.float32) * (1 - mask[..., None])
    return Image.fromarray(arr.astype(np.uint8), "RGB")


def grade(img: Image.Image, scene: str):
    arr = np.asarray(img, dtype=np.float32) / 255.0
    night = scene.startswith("night")
    # gentle S-curve
    arr = np.clip((arr - 0.5) * 1.07 + 0.5, 0, 1)
    lum = arr @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    sat = 1.04 if not night else 1.02
    arr = np.clip(lum[..., None] + (arr - lum[..., None]) * sat, 0, 1)
    # split tone: cool shadows, warm highlights
    shadow = np.array([0.02, 0.05, 0.11], dtype=np.float32) if night else np.array([0.02, 0.05, 0.08], dtype=np.float32)
    high = np.array([0.05, 0.03, 0.01], dtype=np.float32)
    l = lum[..., None]
    arr = arr + shadow * (1 - l) * 0.9 + high * l * 0.7
    arr = np.clip(arr * 255.0, 0, 255)
    return Image.fromarray(arr.astype(np.uint8), "RGB")


# ---------------------------------------------------------------- skyline layout
def row(rng, x0, x1, hmin, hmax, wmin, wmax, gmin, gmax):
    out = []
    x = x0
    while x < x1:
        w = min(rng.randint(wmin, wmax), x1 - x)
        if w < 22:
            break
        out.append({"x": x, "w": w, "h": rng.randint(hmin, hmax),
                    "style": rng.choice(["flat", "flat", "flat", "flat", "setback"])})
        x += w + rng.randint(gmin, gmax)
    return out


def layout():
    rng = random.Random(20261214)
    far = row(rng, 340, 1900, 70, 150, 22, 52, 3, 9)
    mid = row(rng, 400, 1900, 130, 245, 30, 66, 2, 7)
    near = row(rng, 470, 1900, 190, 315, 34, 78, 1, 4)
    landmarks = [
        {"x": 520, "w": 76, "h": 224, "style": "flat"},
        {"x": 600, "w": 84, "h": 262, "style": "flat"},
        {"x": 688, "w": 72, "h": 288, "style": "spire"},
        {"x": 764, "w": 92, "h": 318, "style": "prudential"},
        {"x": 860, "w": 104, "h": 346, "style": "aon"},
        {"x": 968, "w": 116, "h": 372, "style": "hancock"},
        {"x": 1088, "w": 82, "h": 324, "style": "aqua"},
        {"x": 1174, "w": 94, "h": 348, "style": "flat"},
        {"x": 1272, "w": 138, "h": 404, "style": "willis"},
        {"x": 1414, "w": 92, "h": 430, "style": "trump"},
        {"x": 1510, "w": 100, "h": 344, "style": "wacker"},
        {"x": 1614, "w": 84, "h": 306, "style": "flat"},
        {"x": 1702, "w": 90, "h": 282, "style": "flat"},
        {"x": 1796, "w": 78, "h": 252, "style": "flat"},
    ]
    return far, mid, near, landmarks


# ---------------------------------------------------------------- sky and weather
def make_sky(scene):
    if scene.startswith("night"):
        if scene == "night_clear":
            top, mid, bottom = (2, 6, 16), (8, 17, 38), (34, 48, 74)
        elif scene == "night_snow":
            top, mid, bottom = (7, 14, 28), (20, 34, 54), (56, 72, 92)
        elif scene == "night_rain":
            top, mid, bottom = (4, 8, 16), (10, 16, 28), (32, 40, 52)
        else:
            top, mid, bottom = (4, 8, 18), (12, 20, 38), (44, 50, 66)
    else:
        if scene == "day_clear":
            top, mid, bottom = (30, 96, 164), (114, 178, 220), (208, 234, 244)
        elif scene == "day_cloudy":
            top, mid, bottom = (70, 88, 106), (122, 140, 156), (188, 200, 208)
        elif scene == "day_rain":
            top, mid, bottom = (34, 46, 58), (66, 82, 96), (116, 130, 140)
        else:  # day_snow
            top, mid, bottom = (84, 104, 124), (146, 166, 184), (218, 228, 236)
    arr = three_stop(top, mid, bottom)
    # a little vertical banding is fine, but soften it with low-frequency noise
    rng = np.random.default_rng(7)
    low = rng.normal(0, 1.2, (H // 24, W // 24, 1)).astype(np.float32)
    low = np.repeat(np.repeat(low, 24, axis=0), 24, axis=1)[:H, :W]
    arr = np.clip(arr + low, 0, 255)
    return Image.fromarray(arr.astype(np.uint8), "RGB")


def add_celestial(img, scene):
    night = scene.startswith("night")
    clear = "clear" in scene
    if night:
        if clear:
            img = screen(img, glow_layer((1498, 176), 300, (96, 126, 190), 0.42))
            moon = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            d = ImageDraw.Draw(moon)
            d.ellipse([1462, 140, 1534, 212], fill=(236, 244, 255, 250))
            cut = Image.new("L", (W, H), 0)
            ImageDraw.Draw(cut).ellipse([1478, 132, 1558, 212], fill=255)
            a = Image.composite(Image.new("L", (W, H), 0), moon.getchannel("A"), cut)
            moon.putalpha(a)
            img = Image.alpha_composite(img.convert("RGBA"), moon).convert("RGB")
        else:
            img = screen(img, glow_layer((1498, 190), 460, (104, 112, 140), 0.16))
    else:
        if clear:
            img = screen(img, glow_layer((1448, 202), 380, (255, 228, 168), 0.58))
            img = screen(img, glow_layer((1448, 202), 160, (255, 244, 206), 0.5))
            sun = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            d = ImageDraw.Draw(sun)
            d.ellipse([1414, 168, 1482, 236], fill=(255, 240, 190, 255))
            d.ellipse([1424, 178, 1472, 226], fill=(255, 250, 226, 255))
            img = Image.alpha_composite(img.convert("RGBA"), sun).convert("RGB")
        else:
            img = screen(img, glow_layer((1450, 200), 420, (210, 220, 230), 0.16))
    return img


def add_stars(img, scene, rng):
    if scene != "night_clear":
        return img
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(170):
        x, y = rng.randint(20, W - 20), rng.randint(10, 500)
        if (x - 1498) ** 2 + (y - 176) ** 2 < 170 ** 2:
            continue
        a = rng.randint(30, 220)
        r = 1 if rng.random() < 0.84 else 2
        d.ellipse([x - r, y - r, x + r, y + r], fill=(225, 236, 255, a))
        if r == 2 and rng.random() < 0.3:
            d.line([x - 5, y, x + 5, y], fill=(190, 214, 255, a // 4), width=1)
            d.line([x, y - 5, x, y + 5], fill=(190, 214, 255, a // 4), width=1)
    return Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")


def add_clouds(img, scene, rng):
    if scene in ("day_clear", "night_clear"):
        count, alpha, ymax = 3, 26, 360
    elif scene in ("day_snow", "night_snow"):
        count, alpha, ymax = 7, 54, 430
    elif scene in ("day_rain", "night_rain"):
        count, alpha, ymax = 9, 76, 470
    else:
        count, alpha, ymax = 6, 62, 440
    night = scene.startswith("night")
    base = (36, 46, 64) if night else (160, 170, 184)
    if scene == "day_snow":
        base = (208, 218, 228)
    if scene == "night_snow":
        base = (58, 70, 88)
    if scene in ("day_rain", "night_rain"):
        base = (48, 58, 70) if night else (96, 108, 120)

    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(count):
        cx, cy = rng.randint(-180, W + 180), rng.randint(40, ymax)
        cw, ch = rng.randint(320, 760), rng.randint(60, 170)
        col = mix(base, (255, 255, 255), rng.uniform(0, 0.12))
        for _ in range(7):
            dx = rng.randint(-cw // 2, cw // 2)
            dy = rng.randint(-ch // 3, ch // 3)
            ew = rng.randint(cw // 4, cw)
            eh = rng.randint(ch // 2, ch)
            a = int(alpha * rng.uniform(0.5, 1.0))
            d.ellipse([cx + dx - ew // 2, cy + dy - eh // 2,
                       cx + dx + ew // 2, cy + dy + eh // 2], fill=(*col, a))
    layer = layer.filter(ImageFilter.GaussianBlur(30))
    img = Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")
    # a lighter, sharper layer near the horizon gives the clouds some structure
    layer2 = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer2)
    for _ in range(max(2, count // 2)):
        cx, cy = rng.randint(0, W), rng.randint(ymax - 90, ymax)
        cw, ch = rng.randint(180, 460), rng.randint(26, 70)
        a = int(alpha * 0.55)
        d.ellipse([cx - cw // 2, cy - ch // 2, cx + cw // 2, cy + ch // 2],
                  fill=(*mix(base, (255, 255, 255), 0.22), a))
    layer2 = layer2.filter(ImageFilter.GaussianBlur(18))
    return Image.alpha_composite(img.convert("RGBA"), layer2).convert("RGB")


def add_city_glow(img, scene):
    if not scene.startswith("night"):
        return img
    strength = 0.26 if scene == "night_clear" else 0.18
    img = screen(img, glow_layer((1120, HORIZON + 10), 760, (255, 118, 52), strength))
    img = screen(img, glow_layer((1120, HORIZON + 4), 430, (255, 166, 92), strength * 0.7))
    return img


# ---------------------------------------------------------------- buildings
def draw_windows(d, glow, b, scene, rng, near):
    x, w, h = b["x"], b["w"], b["h"]
    top = HORIZON - h
    night = scene.startswith("night")
    snow = "snow" in scene
    margin_x = max(5, int(w * 0.10))
    margin_top = max(8, int(h * 0.06))
    sx = 12 if w > 80 else 11
    sy = 14 if h > 300 else 13
    ww, wh = 3, 5
    cols = max(1, (w - 2 * margin_x) // sx)
    rows = max(1, (h - margin_top - 10) // sy)
    start_x = x + (w - cols * sx) // 2 + (sx - ww) // 2
    start_y = top + margin_top
    lit = rng.uniform(0.14, 0.30) if near else 0.0
    warm = [(255, 190, 104), (255, 214, 146), (255, 172, 88), (238, 226, 196), (178, 206, 242)]
    for r in range(rows):
        for c in range(cols):
            wx = start_x + c * sx
            wy = start_y + r * sy
            if night:
                if rng.random() < lit:
                    col = rng.choice(warm)
                    d.rectangle([wx, wy, wx + ww, wy + wh], fill=(*col, 255))
                    if near and rng.random() < 0.5:
                        glow.rectangle([wx - 1, wy - 1, wx + ww + 1, wy + wh + 1], fill=(*col, 140))
            else:
                if snow:
                    col = (176, 192, 208) if rng.random() < 0.22 else (58, 78, 96)
                else:
                    col = (126, 158, 180) if rng.random() < 0.16 else (34, 54, 72)
                d.rectangle([wx, wy, wx + ww, wy + wh], fill=(*col, 255))


def building_gradient(x, top, w, h, light, dark):
    arr = vertical_gradient(light, dark, h, w)
    return Image.fromarray(arr.astype(np.uint8), "RGB")


def draw_building(img, glow, b, col, scene, rng, near=False):
    x, w, h = b["x"], b["w"], b["h"]
    top = HORIZON - h
    style = b["style"]
    snow = ("snow" in scene) and near
    night = scene.startswith("night")
    d = ImageDraw.Draw(img)

    light = mix(col, (255, 255, 255), 0.09 if night else 0.13)
    dark = mix(col, (0, 0, 0), 0.14)
    body = building_gradient(x, top, w, h, light, dark)
    img.paste(body, (x, top))
    # a thin rim light separates neighbouring towers
    rim = mix(col, (180, 210, 240) if night else (220, 236, 248), 0.35)
    d.line([x, top, x, HORIZON], fill=(*rim, 255), width=1)
    d.line([x + w - 1, top, x + w - 1, HORIZON], fill=(*mix(col, (0, 0, 0), 0.35), 255), width=1)

    if style == "setback":
        inset = max(5, w // 5)
        up_h = max(8, h // 10)
        up = building_gradient(x + inset, top - up_h, w - 2 * inset, up_h,
                               mix(light, (255, 255, 255), 0.04), light)
        img.paste(up, (x + inset, top - up_h))
        if snow:
            d.rectangle([x + inset, top - up_h - 1, x + w - inset - 1, top - up_h + 2],
                        fill=(226, 238, 250, 255))
    elif style == "spire":
        cx = x + w // 2
        d.polygon([(cx - w // 4, top + 2), (cx, top - h // 7), (cx + w // 4, top + 2)],
                  fill=(*col, 255))
        d.line([cx, top - h // 7, cx, top - h // 4], fill=(*light, 255), width=2)
    elif style == "prudential":
        cx = x + w // 2
        d.rectangle([x + w // 4, top - h // 10, x + w - w // 4, top + 2], fill=(*col, 255))
        d.line([cx, top - h // 10, cx, top - h // 4], fill=(*light, 255), width=2)
        if snow:
            d.rectangle([x + w // 4, top - h // 10 - 1, x + w - w // 4, top - h // 10 + 2],
                        fill=(226, 238, 250, 255))
    elif style == "aon":
        d.rectangle([x + 3, top - 5, x + w - 4, top + 2], fill=(*mix(col, (255, 255, 255), 0.08), 255))
        if snow:
            d.rectangle([x + 3, top - 6, x + w - 4, top - 2], fill=(226, 238, 250, 255))
    elif style == "hancock":
        inset = w // 7
        d.polygon([(x + inset, top + 9), (x + w - inset, top + 9),
                   (x + w - inset - 5, top), (x + inset + 5, top)], fill=(*col, 255))
        for ax in (x + w // 3, x + 2 * w // 3):
            d.line([ax, top, ax, top - h // 9], fill=(*light, 255), width=2)
    elif style == "aqua":
        for yy in range(top + 12, HORIZON, 16):
            d.line([x, yy, x + w - 1, yy], fill=(*mix(col, (255, 255, 255), 0.10), 255), width=1)
        d.rectangle([x, top, x + w - 1, top + 6], fill=(*mix(col, (255, 255, 255), 0.16), 255))
        if snow:
            d.rectangle([x, top - 1, x + w - 1, top + 2], fill=(226, 238, 250, 255))
    elif style == "willis":
        d.rectangle([x + 6, top - 16, x + w - 7, top + 2], fill=(*col, 255))
        d.rectangle([x + 24, top - 28, x + w - 25, top + 2], fill=(*col, 255))
        for ax in (x + w // 3, x + 2 * w // 3):
            d.line([ax, top - 28, ax, top - h // 5], fill=(*light, 255), width=2)
        if snow:
            d.rectangle([x + 24, top - 29, x + w - 25, top - 26], fill=(226, 238, 250, 255))
            d.rectangle([x + 6, top - 17, x + w - 7, top - 14], fill=(226, 238, 250, 255))
    elif style == "trump":
        inset = w // 6
        d.polygon([(x + inset, top + 10), (x + w - inset, top + 10),
                   (x + w - inset - 8, top), (x + inset + 8, top)], fill=(*col, 255))
        d.line([x + w // 2, top, x + w // 2, top - h // 7], fill=(*light, 255), width=2)
        if snow:
            d.rectangle([x + inset + 8, top - 1, x + w - inset - 9, top + 2],
                        fill=(226, 238, 250, 255))
    elif style == "wacker":
        d.rectangle([x + 2, top - 10, x + w - 3, top + 2], fill=(*col, 255))
        d.polygon([(x + 2, top - 10), (x + w // 2, top - 24), (x + w - 3, top - 10)],
                  fill=(*col, 255))
        if snow:
            d.rectangle([x + 2, top - 11, x + w - 3, top - 8], fill=(226, 238, 250, 255))

    draw_windows(d, glow, b, scene, rng, near)

    if snow:
        # a soft cap on the roof, drawn before the next building so it can be occluded
        d.rectangle([x, top - 1, x + w - 1, top + 1], fill=(232, 242, 252, 255))
        d.rectangle([x, top + 2, x + w - 1, top + 4], fill=(198, 214, 230, 255))
        if near and rng.random() < 0.4:
            sx = x + rng.randint(3, max(4, w - 16))
            d.rectangle([sx, top + 6, min(x + w - 3, sx + rng.randint(6, 18)), top + 8],
                        fill=(206, 222, 238, 255))

    if h > 340 and rng.random() < 0.65:
        bx, by = x + w // 2, top - max(4, h // 18)
        glow.ellipse([bx - 3, by - 3, bx + 3, by + 3], fill=(255, 44, 34, 230))
        d.ellipse([bx - 1, by - 1, bx + 1, by + 1], fill=(255, 96, 76, 255))


def haze(img, y0, y1, colour, top_a, bottom_a):
    band = np.zeros((y1 - y0, W, 4), dtype=np.uint8)
    t = np.linspace(0, 1, y1 - y0, dtype=np.float32)[:, None]
    a = (top_a + (bottom_a - top_a) * t) * 255
    band[..., :3] = colour
    band[..., 3] = np.clip(a, 0, 255).astype(np.uint8)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    layer.paste(Image.fromarray(band, "RGBA"), (0, y0))
    return Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")


def add_skyline(img, scene, rng):
    far, mid, near, landmarks = layout()
    night = scene.startswith("night")
    snow = "snow" in scene
    rain = "rain" in scene
    if night:
        haze_col = (22, 34, 54) if not rain else (20, 28, 40)
        far_col = mix(haze_col, (8, 14, 28), 0.35)
        mid_col = mix(haze_col, (6, 10, 22), 0.60)
        near_col = (12, 20, 34) if not snow else (16, 26, 42)
        land_col = (14, 23, 38) if not snow else (18, 30, 48)
    else:
        haze_col = (150, 178, 196) if not rain else (96, 112, 124)
        if snow:
            haze_col = (176, 194, 208)
        far_col = mix(haze_col, (92, 120, 140), 0.45)
        mid_col = mix(haze_col, (56, 80, 98), 0.62)
        near_col = (40, 64, 84) if not rain else (30, 44, 58)
        if snow:
            near_col = (58, 82, 102)
        land_col = (46, 70, 90) if not rain else (34, 48, 62)
        if snow:
            land_col = (64, 88, 108)

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    img = img.convert("RGBA")

    for b in far:
        draw_building(img, gd, b, far_col, scene, rng, False)
    img = haze(img, HORIZON - 190, HORIZON + 2, haze_col, 0.0, 0.30)

    for b in mid:
        draw_building(img, gd, b, mid_col, scene, rng, False)
    img = haze(img, HORIZON - 130, HORIZON + 2, haze_col, 0.0, 0.22)

    for b in near:
        draw_building(img, gd, b, near_col, scene, rng, True)
    for b in landmarks:
        draw_building(img, gd, b, land_col, scene, rng, True)

    if night:
        bloom = glow.filter(ImageFilter.GaussianBlur(8))
        img = screen(img.convert("RGB"), bloom).convert("RGBA")
    return img.convert("RGB")


# ---------------------------------------------------------------- water
def add_water(img, scene, rng):
    night = scene.startswith("night")
    rain = "rain" in scene
    snow = "snow" in scene
    if night:
        top = (28, 44, 66) if not rain else (20, 28, 40)
        bottom = (4, 9, 18) if not rain else (5, 9, 15)
        if snow:
            top, bottom = (40, 56, 76), (8, 16, 28)
    else:
        top = (138, 180, 206) if not rain else (92, 110, 122)
        bottom = (30, 60, 82) if not rain else (22, 34, 44)
        if snow:
            top, bottom = (170, 196, 214), (56, 82, 102)
    water = vertical_gradient(top, bottom, H - HORIZON, W)
    arr = np.asarray(img, dtype=np.float32)
    arr[HORIZON:, :, :] = water
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")

    # a bright seam where the water meets the city
    seam = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(seam)
    seam_col = (255, 178, 110) if night else (214, 232, 242)
    for i in range(6):
        sd.line([0, HORIZON + i, W, HORIZON + i],
                fill=(*seam_col, (26 if night else 18) - i * 3), width=1)
    img = Image.alpha_composite(img.convert("RGBA"), seam).convert("RGB")

    # dark reflection anchors under the near skyline
    refl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(refl)
    far, mid, near, landmarks = layout()
    for b in near + landmarks:
        x, w = b["x"], b["w"]
        # dark reflection of the tower itself
        rd.rectangle([x, HORIZON + 2, x + w - 1, HORIZON + rng.randint(60, 130)],
                     fill=(2, 6, 12, 52))
        for _ in range(22):
            ry = rng.randint(HORIZON + 2, HORIZON + 320)
            rx = x + rng.randint(0, max(1, w - 4))
            ln = rng.randint(3, max(4, w // 2))
            a = rng.randint(14, 40)
            rd.line([rx, ry, rx + ln, ry], fill=(2, 6, 12, a), width=rng.randint(1, 3))
        if night:
            col = (255, 172, 96)
        elif snow:
            col = (216, 230, 244)
        else:
            col = (206, 226, 240)
        for _ in range(34):
            ry = rng.randint(HORIZON + 2, HORIZON + 280)
            rx = x + rng.randint(0, max(1, w - 6))
            ln = rng.randint(4, max(5, w // 2))
            a = rng.randint(18, 64)
            rd.line([rx, ry, rx + ln, ry], fill=(*col, a), width=rng.randint(1, 2))
    refl = refl.filter(ImageFilter.GaussianBlur(4))
    img = Image.alpha_composite(img.convert("RGBA"), refl).convert("RGB")

    # ripples
    rip = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(rip)
    for _ in range(620):
        y = rng.randint(HORIZON + 3, H - 2)
        x = rng.randint(-50, W)
        ln = rng.randint(12, 190)
        a = rng.randint(8, 38)
        col = (210, 226, 238) if not night else (112, 144, 182)
        d.line([x, y, x + ln, y], fill=(*col, a), width=1)
    rip = rip.filter(ImageFilter.GaussianBlur(1))
    img = Image.alpha_composite(img.convert("RGBA"), rip).convert("RGB")

    # sun or moon path
    if scene in ("night_clear", "day_clear"):
        cx = 1498 if night else 1448
        col = (214, 230, 255) if night else (255, 246, 218)
        path = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        pd = ImageDraw.Draw(path)
        for _ in range(130):
            y = rng.randint(HORIZON, H)
            ln = rng.randint(5, 40)
            x = cx + rng.randint(-70, 70)
            a = rng.randint(8, 40)
            pd.line([x - ln, y, x + ln, y], fill=(*col, a), width=rng.randint(1, 3))
        path = path.filter(ImageFilter.GaussianBlur(3))
        img = Image.alpha_composite(img.convert("RGBA"), path).convert("RGB")

    # bottom falloff
    grad = np.zeros((H - HORIZON, W, 4), dtype=np.uint8)
    t = np.linspace(0, 1, H - HORIZON, dtype=np.float32)[:, None]
    grad[..., :3] = 2
    grad[..., 3] = (np.clip((t - 0.55) / 0.45, 0, 1) ** 1.5 * 90).astype(np.uint8)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    layer.paste(Image.fromarray(grad, "RGBA"), (0, HORIZON))
    img = Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")
    return img


def add_horizon_glow(img, scene):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    night = scene.startswith("night")
    col = (255, 150, 80) if night else (220, 234, 242)
    for i in range(9):
        a = (30 if night else 18) * (1 - i / 10)
        d.line([0, HORIZON - 4 + i, W, HORIZON - 4 + i], fill=(*col, int(a)), width=1)
    return Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")


# ---------------------------------------------------------------- scenes
def render(scene: str) -> Image.Image:
    rng = random.Random(9001 + sum(ord(c) for c in scene))
    img = make_sky(scene)
    img = add_celestial(img, scene)
    img = add_stars(img, scene, rng)
    img = add_clouds(img, scene, rng)
    img = add_city_glow(img, scene)
    img = add_skyline(img, scene, rng)
    img = add_water(img, scene, rng)
    img = add_horizon_glow(img, scene)
    if "snow" in scene:
        veil = Image.new("RGBA", (W, H), (226, 236, 244, 18))
        img = Image.alpha_composite(img.convert("RGBA"), veil).convert("RGB")
    img = grade(img, scene)
    img = vignette(img, 0.34)
    img = add_grain(img, 2.4, seed=sum(ord(c) for c in scene))
    return img


def sprites():
    OUT.mkdir(parents=True, exist_ok=True)

    s = 32
    yy, xx = np.mgrid[0:s, 0:s].astype(np.float32)
    d = np.sqrt((xx - s / 2 + 0.5) ** 2 + (yy - s / 2 + 0.5) ** 2) / (s / 2)
    a = np.clip(1 - d, 0, 1) ** 1.8
    flake = np.zeros((s, s, 4), dtype=np.uint8)
    flake[..., :3] = 255
    flake[..., 3] = (a * 255).astype(np.uint8)
    Image.fromarray(flake, "RGBA").save(OUT / "flake.png")

    rw, rh = 8, 72
    streak = np.zeros((rh, rw, 4), dtype=np.uint8)
    for y in range(rh):
        t = y / (rh - 1)
        alpha = int(190 * (math.sin(math.pi * t) ** 1.4))
        for x in range(rw):
            dx = abs(x - (rw - 1) / 2) / ((rw - 1) / 2)
            streak[y, x] = (210, 230, 255, int(alpha * (1 - dx * 0.85)))
    Image.fromarray(streak, "RGBA").save(OUT / "rain.png")

    cw, ch = 1024, 380
    cloud = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(cloud)
    rng = random.Random(5)
    for _ in range(26):
        x, y = rng.randint(60, cw - 60), rng.randint(80, ch - 80)
        w, h = rng.randint(100, 330), rng.randint(60, 150)
        d.ellipse([x - w // 2, y - h // 2, x + w // 2, y + h // 2],
                  fill=(235, 242, 250, rng.randint(25, 60)))
    cloud = cloud.filter(ImageFilter.GaussianBlur(28))
    cloud.save(OUT / "cloud.png")

    fw, fh = 1920, 420
    fog = Image.new("RGBA", (fw, fh), (0, 0, 0, 0))
    d = ImageDraw.Draw(fog)
    for _ in range(30):
        x, y = rng.randint(-200, fw), rng.randint(60, fh - 60)
        w, h = rng.randint(300, 900), rng.randint(40, 120)
        d.ellipse([x, y - h // 2, x + w, y + h // 2],
                  fill=(226, 234, 242, rng.randint(12, 36)))
    fog = fog.filter(ImageFilter.GaussianBlur(40))
    fog.save(OUT / "fog.png")

    s = 16
    yy, xx = np.mgrid[0:s, 0:s].astype(np.float32)
    d = np.sqrt((xx - s / 2 + 0.5) ** 2 + (yy - s / 2 + 0.5) ** 2) / (s / 2)
    a = np.clip(1 - d, 0, 1) ** 2.2
    star = np.zeros((s, s, 4), dtype=np.uint8)
    star[..., :3] = 255
    star[..., 3] = (a * 255).astype(np.uint8)
    Image.fromarray(star, "RGBA").save(OUT / "star.png")

    s = 24
    yy, xx = np.mgrid[0:s, 0:s].astype(np.float32)
    d = np.sqrt((xx - s / 2 + 0.5) ** 2 + (yy - s / 2 + 0.5) ** 2) / (s / 2)
    a = np.clip((1 - d) * 2.2, 0, 1)
    dot = np.zeros((s, s, 4), dtype=np.uint8)
    dot[..., :3] = 255
    dot[..., 3] = (a * 255).astype(np.uint8)
    Image.fromarray(dot, "RGBA").save(OUT / "dot.png")

    pw, ph = 470, 64
    pill = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    d = ImageDraw.Draw(pill)
    d.rounded_rectangle([0, 0, pw - 1, ph - 1], radius=ph // 2, fill=(9, 17, 32, 176),
                        outline=(255, 255, 255, 26), width=1)
    pill.save(OUT / "pill.png")

    scrim = np.zeros((H, W, 4), dtype=np.uint8)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    top = np.clip(1 - yy / 300.0, 0, 1) ** 1.2 * 0.55
    bottom = np.clip((yy - 740.0) / 340.0, 0, 1) ** 1.1 * 0.58
    left = np.clip(1 - xx / 340.0, 0, 1) ** 1.4 * 0.30
    alpha = np.clip(top + bottom + left + 0.06, 0, 0.72)
    scrim[..., :3] = 4
    scrim[..., 3] = (alpha * 255).astype(np.uint8)
    Image.fromarray(scrim, "RGBA").save(OUT / "scrim.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--scene", action="append", default=[])
    ap.add_argument("--sprites", action="store_true")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    scenes = ["day_clear", "day_cloudy", "day_rain", "day_snow",
              "night_clear", "night_cloudy", "night_rain", "night_snow"]
    if args.all:
        args.sprites = True
        args.scene = scenes
    if args.sprites:
        sprites()
        print("sprites written")
    for name in args.scene:
        img = render(name)
        path = OUT / f"{name}.jpg"
        img.save(path, "JPEG", quality=84, optimize=True, progressive=False)
        print(f"{path.name}: {path.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
