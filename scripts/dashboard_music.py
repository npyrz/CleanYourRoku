"""Prepare dashboard tracks privately on the relay. Only ready MP3s reach Roku."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit

from local_env import ROOT

CACHE = ROOT / "build" / "dashboard-music"
READY = {}


def prepare(url):
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if parsed.scheme != "https" or not host:
        raise ValueError("Expected an HTTPS track")
    if host == "spotify.com" or host.endswith(".spotify.com") or host == "spotify.link":
        raise ValueError("Spotify needs an alternate audio URL")
    name = "track-" + hashlib.sha256(url.encode()).hexdigest() + ".mp3"
    dest = CACHE / name
    if dest.is_file():
        return dest
    import imageio_ffmpeg
    source = url
    if not parsed.path.lower().endswith(".mp3"):
        if not any(host == site or host.endswith("." + site)
                   for site in ("youtube.com", "youtu.be", "soundcloud.com")):
            raise ValueError("Unsupported track host")
        source = subprocess.check_output(
            [sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-playlist",
             "--playlist-items", "1", "-f", "bestaudio/best", "-g", "--", url],
            text=True, stderr=subprocess.DEVNULL, timeout=75).strip()
        if not source.startswith("https://") or "\n" in source:
            raise ValueError("No playable stream")
    CACHE.mkdir(parents=True, exist_ok=True)
    temp = dest.with_suffix(".part")
    try:
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-y",
                        "-protocol_whitelist", "https,tls,tcp,crypto", "-i", source,
                        "-vn", "-map_metadata", "-1", "-t", "3600", "-b:a", "160k",
                        "-f", "mp3", str(temp)], check=True, timeout=300, stderr=subprocess.DEVNULL)
        if temp.stat().st_size < 1024:
            raise ValueError("Empty audio")
        temp.replace(dest)
    finally:
        temp.unlink(missing_ok=True)
    return dest


def load():
    path = ROOT / "music.local.json"
    if not path.exists():
        return
    try:
        tracks = json.loads(path.read_text(encoding="utf-8-sig"))["tracks"]
        if not isinstance(tracks, list):
            raise ValueError()
    except (OSError, KeyError, TypeError, ValueError):
        print("Check music.local.json: expected a tracks array", flush=True)
        return
    for i, entry in enumerate(tracks, 1):
        try:
            url = entry["audio"] if isinstance(entry, dict) else entry
            if not isinstance(url, str):
                raise ValueError()
            track = prepare(url)
            READY[track.name] = track
        except (KeyError, ImportError, OSError, ValueError, subprocess.SubprocessError) as exc:
            print(f"Skipped dashboard track {i} ({type(exc).__name__})", flush=True)
