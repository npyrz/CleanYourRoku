"""Pictures the relay draws for the dashboard: stock sparklines, allowance rings and news thumbnails.

Roku can place images but can't draw curves, so the relay renders them as PNGs and the
dashboard loads them by name from /m/<token>/. Needs Pillow.
"""
from __future__ import annotations

import hashlib
import html
from http.client import HTTPConnection, HTTPSConnection
import io
import ipaddress
from pathlib import Path
import re
import threading
import time
from urllib.parse import urljoin
from urllib.request import (HTTPDefaultErrorHandler, HTTPErrorProcessor, HTTPHandler, HTTPRedirectHandler,
                            HTTPSHandler, OpenerDirector, Request, UnknownHandler)

from PIL import Image, ImageDraw, ImageOps

GREEN, RED, GREY = (48, 209, 88), (255, 69, 58), (142, 142, 147)   # Apple's dark-mode system colours
SPARK_SIZE = (236, 88)
RING_SIZE = 220
HERO_SIZE = (760, 380)
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) CleanYourRoku/1.3"

_mem = {}            # name -> PNG bytes (sparklines, rings)
_lock = threading.Lock()


def _png(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", compress_level=6)
    return buf.getvalue()


def remember(name, data):
    with _lock:
        _mem[name] = data
        while len(_mem) > 200:
            _mem.pop(next(iter(_mem)))
    return name


def spark(symbol, points, previous, up):
    """Draw a day's prices; returns the image's name. A dotted line marks the previous close."""
    points = [float(p) for p in points if p is not None]
    if len(points) < 3:
        return None
    if len(points) > 90:
        step = len(points) / 90
        points = [points[int(i * step)] for i in range(90)] + [points[-1]]
    s = 3
    w, h = SPARK_SIZE[0] * s, SPARK_SIZE[1] * s
    pad = 6 * s
    lo, hi = min(points), max(points)
    if previous and lo * 0.9 < previous < hi * 1.1:
        lo, hi = min(lo, previous), max(hi, previous)
    span = (hi - lo) or 1
    y = lambda v: pad + (hi - v) / span * (h - 2 * pad)
    xy = [(i / (len(points) - 1) * (w - 2 * pad) + pad, y(v)) for i, v in enumerate(points)]
    colour = GREEN if up else RED
    # Gradient fill under the line, then the line.
    fill = Image.new("L", (1, h))
    fill.putdata([int(105 * max(0, 1 - row / h)) for row in range(h)])
    fill = fill.resize((w, h))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).polygon(xy + [(xy[-1][0], h), (xy[0][0], h)], fill=255)
    img = Image.new("RGBA", (w, h), colour + (0,))
    area = Image.new("RGBA", (w, h), colour + (255,))
    area.putalpha(Image.composite(fill, Image.new("L", (w, h), 0), mask))
    img = Image.alpha_composite(img, area)
    d = ImageDraw.Draw(img)
    if previous and lo <= previous <= hi:
        for x in range(pad, w - pad, 10 * s):
            d.line([(x, y(previous)), (x + 4 * s, y(previous))], fill=(255, 255, 255, 90), width=s)
    d.line(xy, fill=colour + (255,), width=int(2.6 * s), joint="curve")
    img = img.resize(SPARK_SIZE, Image.LANCZOS)
    digest = hashlib.sha1(repr((points, previous, up)).encode()).hexdigest()[:10]
    return remember(f"spark-{re.sub('[^A-Z0-9]', '', symbol)}-{digest}.png", _png(img))


def ring(percent):
    """An activity ring showing what is left: green, amber under 50%, red under 20%."""
    percent = max(0, min(100, int(percent)))
    name = f"ring-{percent}.png"
    with _lock:
        if name in _mem:
            return name
    s = 4
    size, width = RING_SIZE * s, 24 * s
    colour = GREEN if percent >= 50 else ((255, 159, 10) if percent >= 20 else RED)
    img = Image.new("RGBA", (size, size), colour + (0,))
    d = ImageDraw.Draw(img)
    box = [width // 2, width // 2, size - width // 2, size - width // 2]
    d.arc(box, 0, 360, fill=colour + (56,), width=width)
    if percent:
        import math
        end = -90 + 3.6 * percent
        d.arc(box, -90, end, fill=colour + (255,), width=width)
        r = (size - width) / 2 - 0   # round caps
        for angle in (-90, end):
            cx = size / 2 + r * math.cos(math.radians(angle))
            cy = size / 2 + r * math.sin(math.radians(angle))
            # The arc is drawn inward from the box edge, so its centre line sits half a width in.
            cx += (size / 2 - cx) * (width / 2) / r
            cy += (size / 2 - cy) * (width / 2) / r
            d.ellipse([cx - width / 2, cy - width / 2, cx + width / 2, cy + width / 2], fill=colour + (255,))
    return remember(name, _png(img.resize((RING_SIZE, RING_SIZE), Image.LANCZOS)))


# ----- News thumbnails -----

class _Public:
    """Refuses to send a request to your own network, so a story's link can't point the relay at it.

    This looks at the address actually connected to. Looking the name up first isn't enough: the
    answer can change between the check and the connection."""

    def connect(self):
        super().connect()
        if not ipaddress.ip_address(self.sock.getpeername()[0]).is_global:
            self.close()
            raise ValueError("not a public address")


class _PublicHTTP(_Public, HTTPConnection):
    pass


class _PublicHTTPS(_Public, HTTPSConnection):
    pass


class _Http(HTTPHandler):
    def http_open(self, req):
        return self.do_open(_PublicHTTP, req)


class _Https(HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_PublicHTTPS, req)


_web = OpenerDirector()   # http and https only: no file:// or ftp:// links, and no proxy
for _handler in (_Http(), _Https(), HTTPRedirectHandler(), HTTPErrorProcessor(), HTTPDefaultErrorHandler(), UnknownHandler()):
    _web.add_handler(_handler)


def _fetch(url, limit, partial=False):
    with _web.open(Request(url, headers={"User-Agent": USER_AGENT}), timeout=10) as reply:
        data = reply.read(limit + 1)
    if len(data) > limit and not partial:
        raise ValueError("too large")
    return data[:limit]


META = re.compile(r"<meta\b[^>]*>", re.I)


def page_image(url):
    """The picture an article offers for link previews (og:image)."""
    page = _fetch(url, 400_000, partial=True).decode("utf-8", "replace")
    for tag in META.findall(page):
        if re.search(r"""(?:property|name)\s*=\s*["'](?:og:image|twitter:image)(?::src|:url)?["']""", tag, re.I):
            found = re.search(r"""content\s*=\s*["']([^"']+)["']""", tag, re.I)
            if found:
                return urljoin(url, html.unescape(found.group(1)))
    return None


def picture(link, image=None):
    """The picture named in the feed, or the article's own when the feed has none or its address is broken."""
    problem = ValueError("no picture")
    for find in (lambda: image, lambda: link and page_image(link)):
        try:
            source = find()
            if not source:
                continue
            # Only web formats: Pillow hands some others, such as EPS, to outside programs.
            img = Image.open(io.BytesIO(_fetch(source, 12_000_000)), formats=("JPEG", "PNG", "WEBP", "GIF"))
            if img.width * img.height > 60_000_000 or min(img.size) < 120:
                raise ValueError("unusable size")
            return img.convert("RGB")
        except Exception as error:
            problem = error
    raise problem


class Thumbs:
    """Fetches article pictures in the background and keeps rounded copies on disk."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.missing = {}      # key -> when it last failed
        self.busy = set()
        self.lock = threading.Lock()
        self.slots = threading.Semaphore(3)

    def name(self, link, image=None):
        """The thumbnail's name if it is ready. Otherwise starts fetching it and returns None."""
        if not link and not image:
            return None
        key = hashlib.sha1((link or image).encode()).hexdigest()[:20]
        path = self.folder / f"{key}.png"
        if path.exists():
            return f"news-{key}.png"
        with self.lock:
            if key in self.busy or time.time() - self.missing.get(key, 0) < 3600 * 6:
                return None
            self.busy.add(key)
        threading.Thread(target=self._get, args=(key, path, link, image), daemon=True).start()
        return None

    def _get(self, key, path, link, image):
        try:
            with self.slots:
                img = ImageOps.fit(picture(link, image), HERO_SIZE, Image.LANCZOS, centering=(0.5, 0.35))
                mask = Image.new("L", (HERO_SIZE[0] * 2, HERO_SIZE[1] * 2), 0)
                ImageDraw.Draw(mask).rounded_rectangle([0, 0, mask.width - 1, mask.height - 1], radius=64, fill=255)
                img.putalpha(mask.resize(HERO_SIZE, Image.LANCZOS))
                self.folder.mkdir(parents=True, exist_ok=True)
                temp = path.with_suffix(".tmp")
                temp.write_bytes(_png(img))
                temp.replace(path)
        except Exception as error:  # a missing picture only means a story without one
            print(f"thumb: {type(error).__name__}", flush=True)
            self.missing[key] = time.time()
        finally:
            with self.lock:
                self.busy.discard(key)

    def prune(self, days=4):
        cutoff = time.time() - days * 86400
        for path in self.folder.glob("*.png"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
            except OSError:
                pass

    def read(self, name):
        match = re.fullmatch(r"news-([0-9a-f]{20})\.png", name)
        if match:
            try:
                return (self.folder / f"{match.group(1)}.png").read_bytes()
            except OSError:
                return None
        with _lock:
            return _mem.get(name)
