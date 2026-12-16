#!/usr/bin/env python3
"""Build the sideload zip: build/cleanyourroku.zip.

    python3 scripts/build_zip.py

Packs only the app, with `manifest` at the top level. Leaves out the guide
screenshots. Rounds the corners of the pulled app logos so they match the
launcher's rounded tiles. If build/live-panel.local.json exists, its relay
address (from .env, or the older build/live-panel.local.json) goes into the
zip's source/live-panel.json; the tracked copy keeps an empty endpoint so no
address or token is ever committed.

Needs Pillow (pip3 install pillow).
"""
from __future__ import annotations

import fnmatch
import io
import json
from pathlib import Path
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


def live_panel_config() -> bytes:
    """The relay address goes only into the zip: from .env (LIVE_PANEL_HOST, _PORT, _TOKEN), else the old JSON."""
    load_env()
    local = ROOT / "build" / "live-panel.local.json"
    cfg = json.loads(local.read_text(encoding="utf-8-sig")) if local.is_file() else {}
    host = env("LIVE_PANEL_HOST", cfg.get("host"))
    token = env("LIVE_PANEL_TOKEN", cfg.get("token"))
    port = env("LIVE_PANEL_PORT", cfg.get("port", 8769))
    endpoint = f"http://{host}:{port}/panel/{token}" if host and token else ""
    return json.dumps({"endpoint": endpoint}).encode()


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
    count = 0
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for path in files():
            name = path.relative_to(ROOT).as_posix()
            if any(fnmatch.fnmatch(name, pat) for pat in SKIP):
                continue
            if name == "source/home.json":
                data = config
            elif name == "source/live-panel.json":
                data = live_panel_config()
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
