#!/usr/bin/env python3
"""Build the sideload zip: build/cleanyourroku.zip.

    python3 scripts/build_zip.py

Packs only the app, with `manifest` at the top level. Leaves out the guide
screenshots. Rounds the corners of the pulled app logos so they match the
launcher's rounded tiles. If build/live-panel.local.json exists, its relay
address (from .env, or the older build/live-panel.local.json) goes into the
zip's source/live-panel.json, and so does your own dashboard feed
(DASHBOARD_FEED_URL and DASHBOARD_FEED_KEY) if you set one. The tracked copy
keeps an empty endpoint so no address, token or key is ever committed.

Needs Pillow (pip3 install pillow).
"""
from __future__ import annotations

import fnmatch
import io
import ipaddress
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
import zipfile

from PIL import Image, ImageDraw

from home_config import home
from local_env import env, load_env

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build" / "cleanyourroku.zip"
SKIP = ["fonts/*.txt", "images/roku-*", "images/roku-rows/*", "images/dreamer-tv-*", "images/phone-remote.png", "*.DS_Store"]
LOGO_RADIUS = 28
LOGO_SIZE = (300, 225)   # shown at 288x216; a pulled logo is ~540x405, which costs 4x the texture memory
# Roku decodes every image to a full-size texture (width x height x 4 bytes) and the
# whole app shares about 100 MB with the Roku home screen. These shrink at build time;
# the art is soft gradients and blurs, so the TV scales them back up with no visible loss.
SHRINK = {
    "images/weather/fog.png": (480, 105),
}


def png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def rounded_logo(path: Path) -> bytes:
    img = Image.open(path).convert("RGBA").resize(LOGO_SIZE, Image.LANCZOS)
    scale = 4
    w, h = img.size
    mask = Image.new("L", (w * scale, h * scale), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w * scale - 1, h * scale - 1], radius=LOGO_RADIUS * scale, fill=255)
    mask = mask.resize((w, h), Image.LANCZOS)
    alpha = Image.new("L", (w, h), 0)
    alpha.paste(img.getchannel("A"), (0, 0), mask)
    img.putalpha(alpha)
    return png(img)


def dashboard_feed() -> dict | None:
    """Your own feed for the two news cards (docs/dashboard-feed.md), or None. Errors never repeat the address or key."""
    url, key = env("DASHBOARD_FEED_URL"), env("DASHBOARD_FEED_KEY", "")
    if not url:
        if key:
            raise ValueError("DASHBOARD_FEED_KEY needs a DASHBOARD_FEED_URL")
        return None
    plain = re.compile(r"[\x21-\x7e]+")   # what fits in a web address or a header: no spaces, line breaks or accents
    try:
        parts = urlsplit(url)
        valid = (plain.fullmatch(url) and parts.scheme in ("http", "https") and parts.hostname
                 and parts.port != 0 and "@" not in parts.netloc and "#" not in url)
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("DASHBOARD_FEED_URL must look like https://example.com/dashboard or "
                         "http://<address>:<port>/dashboard. The key goes in DASHBOARD_FEED_KEY")
    if key and not plain.fullmatch(key):
        raise ValueError("DASHBOARD_FEED_KEY can't contain spaces or line breaks. Leave out the word Bearer")
    if key and parts.scheme == "http":
        try:
            public = ipaddress.ip_address(parts.hostname).is_global
        except ValueError:
            public = False   # a name, such as one your router gives out
        if public:
            raise ValueError("Use https in DASHBOARD_FEED_URL: over http, anyone on the way can read the key")
    return {"url": url, "key": key}


def live_panel_config() -> bytes:
    """The relay address goes only into the zip: from .env (LIVE_PANEL_HOST, _PORT, _TOKEN), else the old JSON."""
    load_env()
    local = ROOT / "build" / "live-panel.local.json"
    cfg = json.loads(local.read_text(encoding="utf-8-sig")) if local.is_file() else {}
    host = env("LIVE_PANEL_HOST", cfg.get("host"))
    token = env("LIVE_PANEL_TOKEN", cfg.get("token"))
    port = env("LIVE_PANEL_PORT", cfg.get("port", 8769))
    endpoint = f"http://{host}:{port}/panel/{token}" if host and token else ""
    config = {"endpoint": endpoint}
    feed = dashboard_feed()
    if feed:
        config["feed"] = feed
    return json.dumps(config).encode()


def files():
    yield ROOT / "manifest"
    yield ROOT / "mychannel.json"
    for folder in ("source", "components", "images", "fonts"):
        for path in sorted((ROOT / folder).rglob("*")):
            if path.is_file():
                yield path


def main():
    OUT.parent.mkdir(exist_ok=True)
    config = json.dumps(home(), ensure_ascii=False).encode()
    panel = live_panel_config()   # before the zip is opened, so a wrong setting leaves the last good zip alone
    count = 0
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for path in files():
            name = path.relative_to(ROOT).as_posix()
            if any(fnmatch.fnmatch(name, pat) for pat in SKIP):
                continue
            if name == "source/home.json":
                data = config
            elif name == "source/live-panel.json":
                data = panel
            elif fnmatch.fnmatch(name, "images/app_*.png") and name not in ("images/app_uxd.png", "images/app_family.png"):
                data = rounded_logo(path)
            elif name in SHRINK:
                data = png(Image.open(path).convert("RGBA").resize(SHRINK[name], Image.LANCZOS))
            else:
                data = path.read_bytes()
            z.writestr(name, data)
            count += 1
    print(f"Wrote {OUT.relative_to(ROOT)} ({count} files, {OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
