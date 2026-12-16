"""Turn a one-minute skyline clip into hours of video without storing hours of video.

A Roku stops with an error when a playlist jumps back to its first segment, even with the
standard discontinuity marker. So the relay serves the same few segments over and over, but
moves their clocks forward on every pass. To the TV it is one long, ordinary film.

A .ts file is a row of 188-byte packets. Three things in them have to keep counting up:
the presentation and decode times (PTS, DTS), the program clock (PCR), and each stream's
packet counter.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

PACKET = 188
HOURS = 12          # the TV reopens the clip behind a matching picture when this runs out
CLOCK = 90_000      # ticks per second
FPS = 30            # scripts/make_skyline.py renders at this rate
AAC_TICKS = 1024 * CLOCK // 48000  # 48 kHz AAC-LC in dashboard_music.py


def segments(playlist: str) -> list[tuple[float, str]]:
    """(seconds, file name) for one pass through the clip."""
    rows, seconds = [], 0.0
    for line in playlist.splitlines():
        if line.startswith("#EXTINF:"):
            seconds = float(line[8:].split(",")[0])
        elif line.endswith(".ts"):
            rows.append((seconds, line))
    return rows


def endless(playlist: str) -> str:
    """A playlist that runs for HOURS: every pass asks for the same files with its own ?pass= number."""
    rows = segments(playlist)
    elapsed = 0.0
    lines = ["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:5", "#EXT-X-MEDIA-SEQUENCE:0", "#EXT-X-PLAYLIST-TYPE:VOD"]
    # A song list and a skyline have different loop lengths. End both renditions
    # within one segment of the same 12-hour mark.
    n = 0
    while rows and elapsed < HOURS * 3600:
        for seconds, name in rows:
            if seconds <= 0:
                raise ValueError("Empty HLS segment")
            lines += [f"#EXTINF:{seconds:.6f},", f"{name}?pass={n}" if n else name]
            elapsed += seconds
            if elapsed >= HOURS * 3600:
                break
        n += 1
    return "\n".join(lines + ["#EXT-X-ENDLIST"]) + "\n"


def seconds_in(playlist_file: Path) -> float:
    return sum(seconds for seconds, _ in segments(playlist_file.read_text(encoding="utf-8")))


def joined(files: list[Path], skip: int, frame_ticks: int) -> str:
    """Different recordings as one long film, starting `skip` segments into the first.

    Each address carries how far to move that segment: ?by= is the time in clock ticks, and
    cc= has one digit per stream for its packet counter. All files must come from the same encoder.
    """
    lines = ["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:5", "#EXT-X-MEDIA-SEQUENCE:0", "#EXT-X-PLAYLIST-TYPE:VOD"]
    elapsed, ticks, steps = 0.0, 0, {}
    for file in files:
        rows = segments(file.read_text(encoding="utf-8"))
        per_pass, counts = clip(file, file.stat().st_mtime, frame_ticks)
        ticks -= round(sum(seconds for seconds, _ in rows[:skip]) * CLOCK / frame_ticks) * frame_ticks
        move = f"?by={ticks % 2 ** 33}&cc=" + "".join(f"{steps.get(stream, 0):x}" for stream in sorted(counts))
        for seconds, name in rows[skip:]:
            lines += [f"#EXTINF:{seconds:.6f},", name + move]
            elapsed += seconds
            if elapsed >= HOURS * 3600:
                return "\n".join(lines + ["#EXT-X-ENDLIST"]) + "\n"
        ticks += per_pass + frame_ticks   # listed lengths can be a frame short, and a pause is safer than an overlap
        steps = {stream: (steps.get(stream, 0) + count) % 16 for stream, count in counts.items()}
        skip = 0
    return "\n".join(lines + ["#EXT-X-ENDLIST"]) + "\n"


def _counters(data: bytes):
    """First and last packet counter of every stream in a segment."""
    first, last = {}, {}
    for at in range(0, len(data) - PACKET + 1, PACKET):
        if data[at + 3] & 0x10:      # only packets that carry data advance the counter
            stream = (data[at + 1] & 0x1F) << 8 | data[at + 2]
            count = data[at + 3] & 0x0F
            first.setdefault(stream, count)
            last[stream] = count
    return first, last


@lru_cache(maxsize=512)
def clip(playlist_file: Path, _changed: float, frame_ticks: int):
    """(ticks per pass, how far each stream's counter moves per pass) for a clip on disk."""
    rows = segments(playlist_file.read_text(encoding="utf-8"))
    frames = round(sum(seconds for seconds, _ in rows) * CLOCK / frame_ticks)
    first = _counters((playlist_file.parent / rows[0][1]).read_bytes())[0]
    last = _counters((playlist_file.parent / rows[-1][1]).read_bytes())[1]
    return frames * frame_ticks, {stream: (last.get(stream, 0) + 1 - count) % 16 for stream, count in first.items()}


def _move_time(buf: bytearray, at: int, ticks: int) -> None:
    """PTS and DTS: 33 bits spread over five bytes."""
    value = (buf[at] >> 1 & 7) << 30 | buf[at + 1] << 22 | (buf[at + 2] >> 1) << 15 | buf[at + 3] << 7 | buf[at + 4] >> 1
    value = (value + ticks) & 0x1FFFFFFFF
    buf[at] = buf[at] & 0xF1 | (value >> 30 & 7) << 1
    buf[at + 1] = value >> 22 & 0xFF
    buf[at + 2] = (value >> 15 & 0x7F) << 1 | 1
    buf[at + 3] = value >> 7 & 0xFF
    buf[at + 4] = (value & 0x7F) << 1 | 1


def moved(data: bytes, passes: int, playlist_file: Path, frame_ticks: int = CLOCK // FPS) -> bytes:
    """The segment as it should look on pass number `passes` (0 is the file itself)."""
    if not passes:
        return data
    per_pass, steps = clip(playlist_file, playlist_file.stat().st_mtime, frame_ticks)
    return _shift(data, per_pass * passes, {stream: step * passes % 16 for stream, step in steps.items()})


def placed(data: bytes, ticks: int, digits: str, playlist_file: Path, frame_ticks: int) -> bytes:
    """The segment at its place in a joined() playlist."""
    streams = sorted(clip(playlist_file, playlist_file.stat().st_mtime, frame_ticks)[1])
    return _shift(data, ticks, {stream: int(digit, 16) for stream, digit in zip(streams, digits)})


def _shift(data: bytes, ticks: int, steps: dict) -> bytes:
    buf = bytearray(data)
    for at in range(0, len(buf) - PACKET + 1, PACKET):
        flags = buf[at + 3]
        step = steps.get((buf[at + 1] & 0x1F) << 8 | buf[at + 2], 0)
        if step:
            buf[at + 3] = flags & 0xF0 | (flags + step) & 0x0F
        body = at + 4
        if flags & 0x20:             # adaptation field, which may hold the program clock
            length = buf[body]
            if length and buf[body + 1] & 0x10:
                p = body + 2
                clock = buf[p] << 25 | buf[p + 1] << 17 | buf[p + 2] << 9 | buf[p + 3] << 1 | buf[p + 4] >> 7
                clock = (clock + ticks) & 0x1FFFFFFFF
                buf[p:p + 4] = (clock >> 1).to_bytes(4, "big")
                buf[p + 4] = buf[p + 4] & 0x7F | (clock & 1) << 7
            body += 1 + length
        if buf[at + 1] & 0x40 and flags & 0x10 and buf[body:body + 3] == b"\x00\x00\x01" and buf[body + 3] >> 4 in (0xC, 0xD, 0xE):
            kinds = buf[body + 7] >> 6
            if kinds & 2:
                _move_time(buf, body + 9, ticks)
            if kinds == 3:
                _move_time(buf, body + 14, ticks)
    return bytes(buf)
