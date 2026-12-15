#!/usr/bin/env python3
"""Build the moving Chicago backgrounds: one seamless loop per kind of weather, day and night.

    python3 scripts/make_skyline.py --source <folder of clips> [--only snow-night] [--preview]

Each scene strings a few real aerial shots together with slow dissolves (the last one
dissolves back into the first, so the loop has no visible seam), grades them to the
weather and adds layered snow, rain, fog or lightning. Every scene is written twice:

    <scene>-home   frosted glass behind the app tray on Home
    <scene>-dash   frosted glass behind each dashboard card

Roku can't blur what is behind a card, so the blur is baked into the video here. The card
boxes below must match components/HomeScene.xml and components/Dashboard.xml.

The first frame of each is also saved as a .jpg, which the TV shows while the video starts.
The relay streams build/video/ to the TV as HLS. Needs numpy, opencv-python and ffmpeg.
Footage credits are in CREDITS.md; the clips themselves are not part of the repo.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys

import cv2
import numpy as np

import sky_loop

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build" / "video"
W, H, FPS = 1920, 1080, 30
FADE = 54                 # frames in each dissolve

# Frosted boxes: x, y, width, height, corner radius.
HOME_GLASS = [(130, 430, 1660, 474, 44)]
DASH_GLASS = [
    (56, 152, 440, 344, 36), (56, 520, 440, 516, 36),                          # weather, AI usage
    (520, 152, 880, 244, 36), (520, 420, 428, 616, 36), (972, 420, 428, 616, 36),   # scores, news, news
    (1424, 152, 440, 512, 36), (1424, 688, 440, 348, 36),                      # stocks, Polymarket
]

# name: (file, start second, seconds of source, slow-down)
SHOTS = {
    "lakefront":  ("every.webm", 1.2, 6.4, 2.0),
    "river-train": ("every.webm", 8.0, 9.2, 1.5),
    "river-bend": ("every.webm", 17.5, 7.8, 1.6),
    "river-west": ("every.webm", 25.6, 4.7, 2.2),
    "navy-pier":  ("every.webm", 106.15, 4.9, 2.2),
    "shoreline":  ("every.webm", 111.3, 4.9, 2.2),
    "clouds-n":   ("every.webm", 50.65, 3.6, 2.8),
    "clouds-s":   ("every.webm", 54.45, 3.3, 2.8),
    "rooftops":   ("bird.webm", 0.3, 15.2, 1.0),
    "rooftops2":  ("bird.webm", 32.6, 7.6, 1.6),
    "bridges":    ("daynight.webm", 5.1, 4.7, 2.4),
    "grant-dusk": ("daynight.webm", 16.2, 7.1, 1.8),
    "willis-a":   ("daynight.webm", 23.65, 8.6, 1.6),
    "willis-b":   ("daynight.webm", 10.05, 5.9, 2.0),
    "drive":      ("1773.mp4", 1.0, 16.0, 1.0),
    "drive2":     ("1773.mp4", 17.0, 14.5, 1.0),
    "wet-window": ("46192.mp4", 0.3, 7.4, 1.0),
    "north-dusk": ("night4k.webm", 22.7, 10.2, 1.4),
    "loop-night": ("night4k.webm", 153.0, 14.0, 1.0),
    "purple":     ("night4k.webm", 177.6, 21.0, 1.0),
    "aon-night":  ("night4k.webm", 292.7, 11.9, 1.2),
    "pan-night":  ("night4k.webm", 314.0, 20.0, 1.0),
    "sun-a":      ("sunrise4k.webm", 41.0, 18.0, 1.0),
    "sun-b":      ("sunrise4k.webm", 158.2, 18.0, 1.0),
    "sun-c":      ("sunrise4k.webm", 127.0, 14.0, 1.0),
    "hancock":    ("sunrise4k.webm", 480.2, 16.0, 1.0),
    "oak-beach":  ("sunrise4k.webm", 523.3, 10.5, 1.0),
    "lake-bend":  ("sunrise4k.webm", 594.3, 16.0, 1.0),
    "west-loop":  ("sunrise4k.webm", 351.6, 6.4, 1.8),
    "gold-loop":  ("every.webm", 179.0, 7.2, 1.8),
}

# scene: shots, and how to light it. haze is (strength, b, g, r); sat/contrast/gain are multipliers.
SCENES = {
    "clear-day":    dict(shots=["hancock", "river-train", "lake-bend", "river-bend", "oak-beach"], sat=1.04),
    "partly-day":   dict(shots=["shoreline", "clouds-n", "west-loop", "navy-pier", "clouds-s"], sat=0.98),
    "cloudy-day":   dict(shots=["bridges", "rooftops", "lakefront"], sat=0.82, gain=0.97),
    "golden":       dict(shots=["sun-a", "gold-loop", "sun-b", "sun-c"], sat=1.05),
    "clear-night":  dict(shots=["pan-night", "north-dusk", "loop-night", "aon-night"], gain=1.12),
    "cloudy-night": dict(shots=["willis-a", "grant-dusk", "willis-b"], gain=1.08),
    "snow-day":     dict(shots=["rooftops", "bridges", "rooftops2"], sat=0.55, contrast=0.88, gain=1.08,
                         haze=(0.34, 226, 220, 214), fx="snow"),
    "snow-night":   dict(shots=["willis-a", "grant-dusk", "willis-b"], sat=0.78, gain=1.10, haze=(0.17, 120, 116, 124), fx="snow"),
    "rain-day":     dict(shots=["drive", "wet-window", "drive2"], sat=0.70, gain=0.86, haze=(0.16, 168, 158, 146), fx="rain"),
    "rain-night":   dict(shots=["willis-b", "drive", "willis-a"], sat=0.86, gain=0.92, haze=(0.08, 92, 80, 72), fx="rain"),
    "storm-day":    dict(shots=["wet-window", "drive", "bridges"], sat=0.72, gain=0.72, haze=(0.10, 130, 116, 104), fx="storm"),
    "storm-night":  dict(shots=["willis-a", "drive2", "willis-b"], sat=0.80, gain=0.80, haze=(0.08, 96, 78, 70), fx="storm"),
    "fog-day":      dict(shots=["bridges", "rooftops", "lakefront"], sat=0.45, contrast=0.82, gain=1.02,
                         haze=(0.58, 214, 211, 207), fx="fog"),
    "fog-night":    dict(shots=["willis-a", "willis-b", "grant-dusk"], sat=0.75, gain=1.05, haze=(0.26, 112, 108, 118), fx="fog"),
}


def ffmpeg():
    import shutil
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


# ---------- reading and slowing the footage ----------

def source_frames(folder, name):
    """1080p frames of one shot, slowed with motion interpolation so it stays smooth."""
    file, start, length, slow = SHOTS[name]
    cmd = [ffmpeg(), "-v", "error", "-ss", str(start), "-i", str(folder / file), "-t", str(length), "-an",
           "-vf", f"fps={FPS},scale={W}:{H}:flags=lanczos:force_original_aspect_ratio=increase,crop={W}:{H}",
           "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    # Shots are cut short on purpose, so ffmpeg's broken-pipe notes are noise; montage() catches a short source.
    pipe = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=W * H * 3 * 4)

    def raw():
        while True:
            data = pipe.stdout.read(W * H * 3)
            if len(data) < W * H * 3:
                break
            yield np.frombuffer(data, np.uint8).reshape(H, W, 3)
        pipe.stdout.close()
        pipe.wait()

    if slow <= 1.0:
        yield from raw()
        return
    flow_engine = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST)
    sw, sh = W // 3, H // 3
    gx, gy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
    previous = small = None
    index, position = 0, 0.0
    for frame in raw():
        now = cv2.cvtColor(cv2.resize(frame, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        if previous is None:
            previous, small = frame, now
            continue
        forward = backward = None
        while position < index + 1:
            f = position - index
            if f < 0.02:
                yield previous
            else:
                if forward is None:
                    forward = cv2.resize(cv2.GaussianBlur(flow_engine.calc(small, now, None), (0, 0), 2), (W, H)) * 3
                    backward = cv2.resize(cv2.GaussianBlur(flow_engine.calc(now, small, None), (0, 0), 2), (W, H)) * 3
                a = cv2.remap(previous, gx - f * forward[..., 0], gy - f * forward[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
                b = cv2.remap(frame, gx - (1 - f) * backward[..., 0], gy - (1 - f) * backward[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
                yield cv2.addWeighted(a, 1 - f, b, f, 0)
            position += 1 / slow
        previous, small, index = frame, now, index + 1


def shot_length(name):
    _, _, length, slow = SHOTS[name]
    return int((length * FPS - 2) * max(slow, 1.0)) - 2


def montage(folder, names):
    """All shots with dissolves between them; the final dissolve lands on the very first frames."""
    first_head, tail = None, None
    for n, name in enumerate(names):
        want = shot_length(name)
        if want < FADE * 2 + 10:
            raise SystemExit(f"{name} is too short to dissolve")
        tail_now = []
        head = []
        for i, frame in enumerate(source_frames(folder, name)):
            if i >= want:
                break
            if i < FADE:
                if n == 0:
                    head.append(frame)
                else:
                    k = smooth((i + 1) / (FADE + 1))
                    yield cv2.addWeighted(tail[i], 1 - k, frame, k, 0)
            elif i >= want - FADE:
                tail_now.append(frame)
            else:
                yield frame
        if len(tail_now) < FADE:
            raise SystemExit(f"{name}: source ran out ({len(tail_now)} tail frames)")
        if n == 0:
            first_head = head
        tail = tail_now
    for i in range(FADE):
        k = smooth((i + 1) / (FADE + 1))
        yield cv2.addWeighted(tail[i], 1 - k, first_head[i], k, 0)


def smooth(x):
    return x * x * (3 - 2 * x)


def montage_length(names):
    # Each shot gives its middle plus one dissolve (the first shot's head is spent on the last dissolve).
    return sum(shot_length(name) - FADE for name in names)


# ---------- light ----------

class Grade:
    def __init__(self, sat=1.0, contrast=1.0, gain=1.0, haze=None, **_):
        ramp = np.arange(256, dtype=np.float32)
        ramp = ((ramp - 118) * contrast + 118) * gain
        # Soft shoulder, so brightened highlights roll off instead of clipping.
        ramp = np.where(ramp > 215, 215 + (ramp - 215) * 0.6, ramp)
        self.lut = np.clip(ramp, 0, 255).astype(np.uint8)
        self.sat = sat
        self.haze = None
        if haze:
            strength, b, g, r = haze
            y = np.linspace(0, 1, H, dtype=np.float32)[:, None]
            # Haze thickens toward the horizon (upper middle) and thins near the camera.
            profile = np.exp(-((y - 0.30) / 0.42) ** 2) * 0.85 + 0.15
            self.mask = np.repeat((profile * strength * 255).astype(np.uint8), W, axis=1)
            self.haze = np.full((H, W, 3), (b, g, r), np.uint8)
        # Darker top and bottom edges keep the clock and captions readable.
        y = np.linspace(0, 1, H, dtype=np.float32)
        shade = 1 - 0.34 * np.clip(1 - y / 0.30, 0, 1) ** 1.3 - 0.22 * np.clip((y - 0.8) / 0.2, 0, 1)
        self.shade = np.repeat(np.repeat((shade[:, None, None] * 255).astype(np.uint8), W, axis=1), 3, axis=2)

    def __call__(self, frame):
        if self.sat != 1.0:
            grey = cv2.cvtColor(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
            frame = cv2.addWeighted(frame, self.sat, grey, 1 - self.sat, 0)
        frame = cv2.LUT(frame, self.lut)
        if self.haze is not None:
            frame = blend(frame, self.haze, self.mask)
        return cv2.multiply(frame, self.shade, scale=1 / 255)


def blend(base, over, mask):
    """over where mask is 255, base where it is 0."""
    m = cv2.merge([mask, mask, mask])
    return cv2.add(cv2.multiply(base, cv2.bitwise_not(m), scale=1 / 255), cv2.multiply(over, m, scale=1 / 255))


# ---------- weather ----------

class Sheet:
    """One layer of drops or flakes on a wrapping sheet that returns to its start after `total` frames."""

    def __init__(self, sheet, total, dx, dy, sway=0, sways=0):
        h, w = sheet.shape
        self.sheet = np.vstack([np.hstack([sheet, sheet]), np.hstack([sheet, sheet])])
        self.h, self.w, self.total = h, w, total
        # Whole turns over the loop, so the last frame meets the first.
        self.turns_y = max(1, round(dy * total / h))
        self.turns_x = round(dx * total / w)
        self.sway, self.sways = sway, max(1, sways)

    def at(self, i):
        t = i / self.total
        y = int(-self.turns_y * self.h * t) % self.h
        x = int(-self.turns_x * self.w * t + self.sway * np.sin(2 * np.pi * self.sways * t)) % self.w
        return self.sheet[y:y + H, x:x + W]


def flakes(rng, count, size, blur, light):
    h, w = H + 200, W + 320
    img = np.zeros((h, w), np.float32)
    for _ in range(count):
        x, y = rng.uniform(0, w), rng.uniform(0, h)
        r = size * rng.uniform(0.7, 1.3)
        level = light * rng.uniform(0.55, 1.0)
        for ox in (-w, 0, w):
            for oy in (-h, 0, h):
                if -60 < x + ox < w + 60 and -60 < y + oy < h + 60:
                    cv2.circle(img, (int((x + ox) * 16), int((y + oy) * 16)), int(r * 16), float(level), -1, cv2.LINE_AA, 4)
    if blur:
        img = cv2.GaussianBlur(np.tile(img, (3, 3)), (0, 0), blur)[h:2 * h, w:2 * w]
    return np.clip(img, 0, 255).astype(np.uint8)


def streaks(rng, count, length, width, slant, light):
    h, w = H + 200, W + 320
    img = np.zeros((h, w), np.float32)
    for _ in range(count):
        x, y = rng.uniform(0, w), rng.uniform(0, h)
        n = length * rng.uniform(0.6, 1.3)
        level = light * rng.uniform(0.4, 1.0)
        for ox in (-w, 0, w):
            for oy in (-h, 0, h):
                a = (int((x + ox) * 16), int((y + oy) * 16))
                b = (int((x + ox - slant * n) * 16), int((y + oy + n) * 16))
                if -200 < x + ox < w + 200 and -200 < y + oy < h + 200:
                    cv2.line(img, a, b, float(level), width, cv2.LINE_AA, 4)
    img = cv2.GaussianBlur(np.tile(img, (3, 3)), (3, 7), 0)[h:2 * h, w:2 * w]
    return np.clip(img, 0, 255).astype(np.uint8)


def clouds(rng, cells):
    """Soft tiling noise for drifting fog."""
    h, w = H + 200, W * 2
    out = np.zeros((h, w), np.float32)
    amp = 1.0
    for octave in range(4):
        n = cells * 2 ** octave
        grid = rng.random((max(2, n // 3), n)).astype(np.float32)
        wrap = np.pad(grid, 2, mode="wrap")
        big = cv2.resize(wrap, (int(w * wrap.shape[1] / grid.shape[1]), int(h * wrap.shape[0] / grid.shape[0])), interpolation=cv2.INTER_CUBIC)
        ox, oy = int(2 * w / grid.shape[1]), int(2 * h / grid.shape[0])
        out += amp * big[oy:oy + h, ox:ox + w]
        amp *= 0.5
    out = (out - out.min()) / (out.max() - out.min())
    return (np.clip((out - 0.30) / 0.6, 0, 1) * 255).astype(np.uint8)


class Weather:
    def __init__(self, kind, total, night, seed=7):
        rng = np.random.default_rng(seed)
        self.kind, self.total, self.night = kind, total, night
        self.layers, self.flashes = [], []
        self.white = np.full((H, W, 3), (255, 252, 248), np.uint8)
        if kind == "snow":
            # Far flakes are small, many and slow; near ones are big, soft and few.
            for count, size, blur, light, dx, dy, sway in (
                    (2600, 0.9, 0.6, 150, 0.5, 2.1, 14), (1700, 1.3, 0.7, 175, 0.9, 3.0, 18),
                    (900, 1.9, 0.9, 200, 1.3, 4.3, 26), (420, 2.8, 1.3, 205, 1.9, 5.9, 34),
                    (170, 4.2, 2.2, 190, 2.8, 8.2, 44), (46, 8.0, 5.0, 150, 4.2, 12.0, 60),
                    (14, 15.0, 10.0, 105, 6.0, 17.0, 80)):
                self.layers.append(Sheet(flakes(rng, count, size, blur, light), total, dx, dy, sway, rng.integers(3, 7)))
        if kind in ("rain", "storm"):
            heavy = 1.35 if kind == "storm" else 1.0
            for count, length, width, light, dy in ((900, 26, 1, 70, 44), (520, 44, 1, 92, 62), (240, 74, 1, 112, 84),
                                                    (70, 120, 2, 88, 112)):
                slant = 0.16 if kind == "storm" else 0.10
                self.layers.append(Sheet(streaks(rng, int(count * heavy), length, width, slant, light), total, -slant * dy, dy))
        if kind in ("fog", "rain", "storm", "snow"):
            sheet = clouds(rng, 5)
            self.mist = Sheet(sheet, total, 1.0, 0.0)
            self.mist.turns_x, self.mist.turns_y = 1, 0
            self.mist2 = Sheet(np.fliplr(sheet).copy(), total, 1.0, 0.0)
            self.mist2.turns_x, self.mist2.turns_y = (2 if kind == "fog" else 1), 0
            strength = {"fog": 0.62, "rain": 0.16, "storm": 0.18, "snow": 0.20}[kind] * (0.6 if night else 1)
            y = np.linspace(0, 1, H, dtype=np.float32)[:, None]
            profile = (np.exp(-((y - 0.42) / 0.36) ** 2)) * strength
            self.mist_mask = np.repeat((profile * 255).astype(np.uint8), W, axis=1)
            colour = (126, 120, 128) if night else (224, 220, 215)
            if kind in ("rain", "storm"):
                colour = (84, 76, 70) if night else (170, 160, 150)
            self.mist_colour = np.full((H, W, 3), colour, np.uint8)
        if kind == "storm":
            # Each strike flickers two or three times, then fades.
            for start in (0.11, 0.36, 0.43, 0.71, 0.90):
                at = int(start * total)
                for offset, level in ((0, 0.9), (3, 0.35), (6, 1.0), (9, 0.55), (13, 0.30), (18, 0.14), (24, 0.05)):
                    self.flashes.append((at + offset, level * (0.75 + 0.25 * rng.random())))
            y = np.linspace(1, 0, H, dtype=np.float32)[:, None]
            x = np.linspace(-1, 1, W, dtype=np.float32)[None, :]
            glow = np.clip(y, 0.12, 1) ** 1.2 * np.exp(-((x - 0.25) / 0.9) ** 2)
            self.glow = np.dstack([glow * 150, glow * 138, glow * 132]).astype(np.float32)

    def flash(self, i):
        level = 0.0
        for at, peak in self.flashes:
            level = max(level, peak * max(0.0, 1 - abs(i - at) / 3))
        return level

    def __call__(self, frame, i):
        if self.kind is None:
            return frame
        if hasattr(self, "mist"):
            sheet = cv2.addWeighted(self.mist.at(i), 0.55, self.mist2.at(i), 0.45, 0)
            frame = blend(frame, self.mist_colour, cv2.multiply(sheet, self.mist_mask, scale=1 / 255))
        level = self.flash(i) if self.flashes else 0
        if level > 0.01:
            frame = cv2.add(cv2.convertScaleAbs(frame, alpha=1 + 0.9 * level), (self.glow * level).astype(np.uint8))
        if self.layers:
            drops = self.layers[0].at(i)
            for layer in self.layers[1:]:
                drops = cv2.max(drops, layer.at(i))
            scale = 0.62 if self.night and self.kind != "snow" else (0.82 if self.night else 0.92)
            if self.kind != "snow" and not self.night:
                scale = 0.75
            frame = blend(frame, self.white, cv2.convertScaleAbs(drops, alpha=scale))
        return frame


# ---------- frosted glass ----------

class Glass:
    """Blurs, darkens and slightly saturates what is behind each card, like a dark system material."""

    def __init__(self, boxes, dim=0.34):
        mask = np.zeros((H * 2, W * 2), np.uint8)
        for x, y, w, h, r in boxes:
            x, y, w, h, r = (v * 2 for v in (x, y, w, h, r))
            cv2.rectangle(mask, (x + r, y), (x + w - r - 1, y + h - 1), 255, -1)
            cv2.rectangle(mask, (x, y + r), (x + w - 1, y + h - r - 1), 255, -1)
            for cx in (x + r, x + w - r - 1):
                for cy in (y + r, y + h - r - 1):
                    cv2.circle(mask, (cx, cy), r, 255, -1)
        self.mask = cv2.resize(mask, (W, H), interpolation=cv2.INTER_AREA)
        self.dim = dim

    def __call__(self, frame):
        small = cv2.resize(frame, (W // 8, H // 8), interpolation=cv2.INTER_AREA)
        small = cv2.GaussianBlur(small, (0, 0), 5.5)
        grey = cv2.cvtColor(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
        small = cv2.addWeighted(small, 1.5, grey, -0.5, 0)
        # Keep bright skies from washing the text out: darken, and compress what is still bright.
        small = cv2.convertScaleAbs(small, alpha=self.dim, beta=14)
        small = cv2.min(small, np.full_like(small, 94))
        return blend(frame, cv2.resize(small, (W, H), interpolation=cv2.INTER_CUBIC), self.mask)


# ---------- output ----------

def encoder(name, fast=False):
    for old in OUT.glob(f"{name}-[0-9]*.ts"):
        old.unlink()
    cmd = [ffmpeg(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
           "-c:v", "libx264", "-preset", "veryfast" if fast else "medium", "-crf", "20", "-maxrate", "11M", "-bufsize", "16M",
           "-profile:v", "high", "-level", "4.1", "-g", "60", "-keyint_min", "60", "-sc_threshold", "0", "-bf", "2",
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-f", "hls", "-hls_time", "4", "-hls_playlist_type", "vod", "-hls_flags", "independent_segments",
           "-hls_segment_filename", str(OUT / f"{name}-%03d.ts"), str(OUT / f"{name}.once")]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE)


def playlist(name):
    """Keep ffmpeg's list of segments. The relay repeats it for hours (scripts/sky_loop.py)."""
    once = OUT / f"{name}.once"
    once.replace(OUT / f"{name}.m3u8")
    return sum(seconds for seconds, _ in sky_loop.segments((OUT / f"{name}.m3u8").read_text()))


def build(folder, scene, preview=False):
    spec = SCENES[scene]
    total = montage_length(spec["shots"])
    night = scene.endswith("night")
    grade = Grade(**spec)
    weather = Weather(spec.get("fx"), total, night)
    glass = {"home": Glass(HOME_GLASS), "dash": Glass(DASH_GLASS)}
    OUT.mkdir(parents=True, exist_ok=True)
    pipes = {} if preview else {key: encoder(f"{scene}-{key}") for key in glass}
    count = 0
    for i, frame in enumerate(montage(folder, spec["shots"])):
        if preview and i not in (total // 8, total // 2, total * 4 // 5):
            count += 1
            continue
        frame = weather(grade(frame), i)
        if i == total // 10 and not preview:
            cv2.imwrite(str(OUT / f"{scene}.still.jpg"), frame, [cv2.IMWRITE_JPEG_QUALITY, 88])   # no glass: credits, fallbacks
        for key, frost in glass.items():
            done = frost(frame)
            if preview:
                cv2.imwrite(str(OUT / f"preview-{scene}-{key}-{i}.jpg"), done)
            else:
                pipes[key].stdin.write(done.tobytes())
                if i == 0:
                    cv2.imwrite(str(OUT / f"{scene}-{key}.jpg"), done, [cv2.IMWRITE_JPEG_QUALITY, 86])
        count += 1
    if not preview:
        for key, pipe in pipes.items():
            pipe.stdin.close()
            if pipe.wait():
                raise SystemExit(f"ffmpeg failed on {scene}-{key}")
            seconds = playlist(f"{scene}-{key}")
        size = sum(p.stat().st_size for p in OUT.glob(f"{scene}-*.ts")) / 1e6
        print(f"{scene}: {count} frames (planned {total}), {seconds:.0f}s loop, {size:.0f} MB", flush=True)
    elif count != total:
        print(f"{scene}: planned {total} frames, got {count}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, required=True, help="folder holding the clips named in SHOTS")
    parser.add_argument("--only", nargs="*", choices=sorted(SCENES), help="build just these scenes")
    parser.add_argument("--preview", action="store_true", help="write three stills per scene instead of video")
    args = parser.parse_args()
    cv2.setNumThreads(6)
    missing = {file for file, *_ in SHOTS.values() if not (args.source / file).exists()}
    if missing:
        sys.exit("Missing clips: " + ", ".join(sorted(missing)))
    for scene in args.only or SCENES:
        build(args.source, scene, args.preview)


if __name__ == "__main__":
    main()
