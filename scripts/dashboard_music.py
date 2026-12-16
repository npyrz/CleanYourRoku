"""Prepare private dashboard playlists, shuffle them, and switch them by local wall time."""
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
import hashlib
import json
from pathlib import Path
import random
import re
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock
import time as clock
from urllib.parse import urlsplit

from local_env import ROOT, zone
import sky_loop

CACHE = ROOT / "build" / "dashboard-music"
MP3_BITRATE = 160_000


@dataclass(frozen=True)
class Playlist:
    tracks: dict
    audio: tuple          # HLS soundtracks: one with every track in order, or one per track to shuffle
    shuffle: bool = False


@dataclass(frozen=True)
class Window:
    start: time
    end: time

    def contains(self, now):
        clock = now.time()
        if self.start < self.end:
            return self.start <= clock < self.end
        return clock >= self.start or clock < self.end

    def next_change(self, now):
        boundary = self.end if self.contains(now) else self.start
        change = datetime.combine(now.date(), boundary, now.tzinfo)
        if change <= now:
            change += timedelta(days=1)
        return int(change.timestamp())


@dataclass
class Queue:
    """What one screen listens to: 12 hours of soundtracks, starting `skip` segments into the first."""
    playlist: Playlist
    files: list
    skip: int = 0
    started: float | None = None   # when its first and latest segments were asked for
    latest: float = 0.0
    name: str = field(default_factory=lambda: f"queue-{secrets.token_hex(6)}.m3u8")

    def playing(self, now):
        """(files finished, segments into the next one) at this moment."""
        if self.started is None:
            return 0, self.skip
        # After a lost connection, go back to where it broke off.
        left = (now if now - self.latest < 60 else self.latest) - self.started
        skip = self.skip
        for done, file in enumerate(self.files):
            rows = sky_loop.segments(file.read_text(encoding="utf-8"))
            for at in range(skip, len(rows)):
                left -= rows[at][0]
                if left < 0:
                    return done, at
            skip = 0
        return len(self.files), 0


SILENT = Playlist({}, ())
PLAYLISTS = {}
OVERNIGHT = None
QUEUES = {}                  # address -> what it is listening to
RECENT = deque(maxlen=100)   # soundtracks heard lately, oldest first
LAST_MP3 = [""]
LOCK = Lock()


def slot(now):
    return "night" if OVERNIGHT and OVERNIGHT.contains(now) else "day"


def panel(now):
    key = slot(now)
    current = PLAYLISTS.get(key, SILENT)
    music = list(current.tracks)
    if current.shuffle and len(music) > 1:
        # For the TV's plain MP3 player, which takes the next name from the newest list it has.
        music = [name for name in random.sample(music, len(music)) if name != LAST_MP3[0]]
    data = {"music": music, "soundtrack": bool(current.audio)}
    if OVERNIGHT:
        data.update(musicSlot=key, musicChangeAt=OVERNIGHT.next_change(now))
    return data


def audio_for(name):
    """The soundtrack a segment belongs to. Any prepared one will do: a screen may still be playing an earlier list."""
    match = re.fullmatch(r"(music-[0-9a-f]{16})-\d{5}\.ts", name)
    audio = CACHE / match[1] / f"{match[1]}.m3u8" if match else None
    return audio if audio and audio.is_file() else None


def deal(playlist, files):
    """Add the whole playlist until there are 12 hours: in order, or shuffled with what was just heard last."""
    files = list(files)
    ours = set(playlist.audio)
    hours = {file: sky_loop.seconds_in(file) / 3600 for file in ours.union(files)}
    # The first file may be part way through, so it does not count.
    while sum(hours[file] for file in files[1:]) < sky_loop.HOURS:
        batch = list(playlist.audio)
        if playlist.shuffle:
            lately = [file for file in [*RECENT, *files] if file in ours][-(len(batch) // 2):]
            batch = sorted(random.sample(batch, len(batch)), key=lambda file: file in lately)
        files += batch
    return files


def tune_in(address):
    """The queue for a screen that opens the dashboard stream, or None without music.

    The TV also reopens the stream when the skyline changes or the connection comes back. The
    music then goes on where it was; only a visit to Home in between starts something new.
    """
    with LOCK:
        playlist = PLAYLISTS.get(slot(datetime.now(zone())), SILENT)
        if not playlist.audio:
            return None
        now = clock.monotonic()
        queue = QUEUES.get(address)
        if queue and queue.playlist is playlist and (queue.started is None or now - queue.latest < 600):
            if queue.started is None:
                return queue   # players ask twice before they begin
            done, skip = queue.playing(now)
            if done < len(queue.files):
                RECENT.extend(queue.files[:done])
                QUEUES[address] = queue = Queue(playlist, deal(playlist, queue.files[done:]), skip)
                return queue
        _leave(address, now)
        QUEUES[address] = queue = Queue(playlist, deal(playlist, []))
        return queue


def tune_out(address):
    """The screen went back to Home, so the next visit to the dashboard starts fresh."""
    with LOCK:
        _leave(address, clock.monotonic())


def _leave(address, now):
    queue = QUEUES.pop(address, None)
    if queue and queue.started is not None:
        RECENT.extend(queue.files[:queue.playing(now)[0] + 1])


def heard(address):
    """A screen asked for a piece of music, so its queue is playing."""
    with LOCK:
        queue = QUEUES.get(address)
        if queue:
            queue.latest = clock.monotonic()
            queue.started = queue.started or queue.latest


def listing(name):
    """The playlist of a queue, by the name master() gave it."""
    with LOCK:
        queue = next((queue for queue in QUEUES.values() if queue.name == name), None)
    return sky_loop.joined(queue.files, queue.skip, sky_loop.AAC_TICKS) if queue else None


def download(url, work):
    """Fetch a finite set, including all HLS fragments, before encoding it."""
    duration = subprocess.check_output(
        [sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-playlist",
         "--playlist-items", "1", "--match-filter", "!is_live",
         "--socket-timeout", "30", "--no-skip-unavailable-fragments",
         "--concurrent-fragments", "4", "--no-progress", "--no-simulate",
         "--print", "after_move:%(duration)s", "--fixup", "never",
         "-f", "bestaudio/best", "-o", "source.media", "--", url],
        cwd=work, text=True, stderr=subprocess.DEVNULL).strip()
    source = work / "source.media"
    if not source.is_file():
        raise ValueError("No downloadable recording")
    return source, None if duration == "NA" else float(duration)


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
    direct = parsed.path.lower().endswith(".mp3")
    if not direct and not any(host == site or host.endswith("." + site)
                              for site in ("youtube.com", "youtu.be", "soundcloud.com")):
        raise ValueError("Unsupported track host")
    import imageio_ffmpeg
    CACHE.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=CACHE) as tmp:
        work = Path(tmp)
        temp = work / name
        if direct:
            source, duration = url, None
            options = ["-protocol_whitelist", "https,tls,tcp,crypto", "-rw_timeout", "30000000", "-f", "mp3"]
        else:
            source, duration = download(url, work)
            options = ["-protocol_whitelist", "file"]
        # Only publish a complete, constant-bitrate MP3. The network timeout
        # applies to stalled reads and leaves long recordings time to finish.
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-xerror",
                        *options, "-i", str(source), "-vn", "-map_metadata", "-1",
                        "-b:a", str(MP3_BITRATE), "-ar", "48000", "-ac", "2", "-f", "mp3", str(temp)],
                       check=True, stderr=subprocess.DEVNULL)
        size = temp.stat().st_size
        # Allow for rounded provider metadata and encoder padding.
        if size < 1024 or (duration is not None and size * 8 / MP3_BITRATE < duration - 2):
            raise ValueError("Incomplete audio")
        temp.replace(dest)
    return dest


def soundtrack(tracks):
    """Encode the configured order once, regardless of how many weather scenes exist."""
    import imageio_ffmpeg

    # Track names are hashes generated by prepare(), never URLs or user paths.
    listing = "".join(f"file '../{name}'\n" for name in tracks)
    key = "music-" + hashlib.sha256(listing.encode()).hexdigest()[:16]
    folder = CACHE / key
    playlist = folder / f"{key}.m3u8"
    if playlist.is_file():
        return playlist
    with TemporaryDirectory(dir=CACHE) as tmp:
        work = Path(tmp)
        (work / "tracks.txt").write_text(listing, encoding="ascii")
        # The skyline starts at 1.4 s + two 30 fps frames. Compensate for
        # the encoder's 1024-sample delay to start audio at the same PTS.
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-loglevel", "error",
                        "-f", "concat", "-safe", "0", "-i", "tracks.txt", "-vn",
                        "-af", "asetpts=N/SR/TB", "-ar", "48000", "-ac", "2",
                        "-c:a", "aac", "-b:a", "160k", "-output_ts_offset", "0.088",
                        "-f", "hls", "-hls_time", "4", "-hls_playlist_type", "vod",
                        "-hls_segment_filename", f"{key}-%05d.ts", playlist.name],
                       cwd=work, check=True, stderr=subprocess.DEVNULL)
        if not sky_loop.segments((work / playlist.name).read_text()):
            raise ValueError("No audio segments")
        (work / "tracks.txt").unlink()
        work.rename(folder)
    return playlist


def master(scene, queue):
    """Let the Roku Video node play both renditions on a single timeline."""
    return ('#EXTM3U\n#EXT-X-VERSION:4\n'
            '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="music",NAME="Dashboard",'
            f'DEFAULT=YES,AUTOSELECT=YES,URI="{queue.name}"\n'
            '#EXT-X-STREAM-INF:BANDWIDTH=12000000,RESOLUTION=1920x1080,'
            'CODECS="avc1.640029,mp4a.40.2",AUDIO="music"\n'
            f'{scene}.m3u8\n').encode()


def load():
    global OVERNIGHT
    PLAYLISTS.clear()
    OVERNIGHT = None
    path = ROOT / "music.local.json"
    if not path.exists():
        return
    try:
        config = json.loads(path.read_text(encoding="utf-8-sig"))
        groups = {"day": config["tracks"]}
        shuffled = {"day": config.get("shuffle", False)}
        window = None
        if "overnight" in config:
            night = config["overnight"]
            groups["night"] = night["tracks"]
            shuffled["night"] = night.get("shuffle", False)
            window = Window(time.fromisoformat(night["from"]), time.fromisoformat(night["until"]))
            if window.start == window.end or window.start.tzinfo or window.end.tzinfo:
                raise ValueError()
        if not all(isinstance(tracks, list) for tracks in groups.values()) or not {*shuffled.values()} <= {True, False}:
            raise ValueError()
        OVERNIGHT = window
    except (OSError, KeyError, TypeError, ValueError):
        print("Check music.local.json tracks, shuffle and optional overnight hours", flush=True)
        return
    # Load the current slot first. Publish each playlist only once its HLS
    # audio is ready, so opening the dashboard never restarts the first track.
    current = slot(datetime.now(zone()))
    for key in sorted(groups, key=lambda k: k != current):
        tracks = configured_tracks(groups[key])
        audio = []
        for part in ([[name] for name in tracks] if shuffled[key] else [list(tracks)] if tracks else []):
            try:
                audio.append(soundtrack(part))
            except (ImportError, OSError, ValueError, subprocess.SubprocessError) as exc:
                print(f"Dashboard audio-only fallback ({type(exc).__name__})", flush=True)
        PLAYLISTS[key] = Playlist(tracks, tuple(audio), shuffled[key])


def configured_tracks(tracks):
    tracks_by_name = {}
    for i, entry in enumerate(tracks, 1):
        try:
            url = entry["audio"] if isinstance(entry, dict) else entry
            if not isinstance(url, str):
                raise ValueError()
            track = prepare(url)
            tracks_by_name[track.name] = track
        except (KeyError, ImportError, OSError, ValueError, subprocess.SubprocessError) as exc:
            print(f"Skipped dashboard track {i} ({type(exc).__name__})", flush=True)
    return tracks_by_name
