"""Exercise dashboard HLS without a TV, network access or a personal playlist."""
from datetime import datetime, time
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import dashboard_music
import sky_loop


class SoundtrackTests(unittest.TestCase):
    def test_overnight_music(self):
        local = ZoneInfo("America/Chicago")
        day = "https://example.com/day.mp3"
        night = "https://example.com/night.mp3"
        config = {"tracks": [day], "overnight": {"from": "21:00", "until": "11:00", "tracks": [night]}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(dashboard_music, "ROOT", Path(tmp)), \
                patch.object(dashboard_music, "PLAYLISTS", {}), patch.object(dashboard_music, "OVERNIGHT", None), \
                patch.object(dashboard_music, "prepare", side_effect=lambda url: Path(url)), \
                patch.object(dashboard_music, "soundtrack", side_effect=lambda names: Path(next(iter(names))).with_suffix(".m3u8")):
            cfg = Path(tmp) / "music.local.json"
            cfg.write_text(json.dumps(config))
            dashboard_music.load()
            for clock, key in [("00:00:00", "night"), ("10:59:59", "night"), ("11:00:00", "day"),
                               ("20:59:59", "day"), ("21:00:00", "night"), ("23:59:59", "night")]:
                now = datetime.combine(datetime.today(), time.fromisoformat(clock), local)
                data = dashboard_music.panel(now)
                self.assertEqual(data["musicSlot"], key)
                self.assertEqual(data["music"], [key + ".mp3"])
                self.assertTrue(data["soundtrack"])
                switch = datetime.fromtimestamp(data["musicChangeAt"], local)
                self.assertGreater(switch, now)
                self.assertEqual(switch.hour, 11 if key == "night" else 21)
                self.assertNotEqual(dashboard_music.slot(switch), key)
                self.assertEqual(dashboard_music.audio_for(key + "-00000.ts"), Path(key + ".m3u8"))
            cfg.write_text(json.dumps({"tracks": [day]}))
            dashboard_music.load()
            self.assertEqual(dashboard_music.panel(now), {"music": ["day.mp3"], "soundtrack": True})

    def test_daylight_saving_keeps_local_hours(self):
        local = ZoneInfo("America/Chicago")
        window = dashboard_music.Window(time(21), time(11))
        for month, date, hours in [(3, 7, 13), (10, 31, 15)]:
            now = datetime(2026, month, date, 21, tzinfo=local)
            self.assertEqual(window.next_change(now) - now.timestamp(), hours * 3600)

    def test_import_long_recording_and_reuse_cache(self):
        def download(args, *, cwd, **kwargs):
            self.assertIn("--no-skip-unavailable-fragments", args)
            (cwd / "source.media").touch()
            return "7300.0\n"

        def encode(args, **kwargs):
            self.assertNotIn("-t", args)
            self.assertNotIn("-to", args)
            self.assertNotIn("timeout", kwargs)
            # A sparse file stands in for a two-hour 160 kb/s MP3.
            with Path(args[-1]).open("wb") as audio:
                audio.truncate(7300 * 20_000)

        with tempfile.TemporaryDirectory() as tmp, patch.object(dashboard_music, "CACHE", Path(tmp)), \
                patch.dict(sys.modules, {"imageio_ffmpeg": Mock()}), \
                patch.object(subprocess, "check_output", side_effect=download) as fetch, \
                patch.object(subprocess, "run", side_effect=encode) as encoder:
            url = "https://soundcloud.com/example/long-set"
            first = dashboard_music.prepare(url)
            self.assertEqual(dashboard_music.prepare(url), first)
            self.assertEqual(list(Path(tmp).iterdir()), [first])
            fetch.assert_called_once()
            encoder.assert_called_once()

    def test_partial_audio_never_enters_cache(self):
        def encode(args, **kwargs):
            Path(args[-1]).write_bytes(bytes(2048))

        with tempfile.TemporaryDirectory() as tmp, patch.object(dashboard_music, "CACHE", Path(tmp)), \
                patch.dict(sys.modules, {"imageio_ffmpeg": Mock()}), \
                patch.object(dashboard_music, "download", return_value=("source.media", 7300)), \
                patch.object(subprocess, "run", side_effect=encode):
            with self.assertRaisesRegex(ValueError, "Incomplete audio"):
                dashboard_music.prepare("https://soundcloud.com/example/long-set")
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_direct_mp3_has_no_duration_limit(self):
        def encode(args, **kwargs):
            self.assertNotIn("-t", args)
            self.assertNotIn("timeout", kwargs)
            self.assertIn("-rw_timeout", args)
            Path(args[-1]).write_bytes(bytes(2048))

        with tempfile.TemporaryDirectory() as tmp, patch.object(dashboard_music, "CACHE", Path(tmp)), \
                patch.dict(sys.modules, {"imageio_ffmpeg": Mock()}), \
                patch.object(subprocess, "run", side_effect=encode):
            self.assertTrue(dashboard_music.prepare("https://example.com/set.mp3").is_file())

    def test_single_variant(self):
        master = dashboard_music.master("snow-night-dash", Path("music-abc.m3u8")).decode()
        self.assertIn('DEFAULT=YES,AUTOSELECT=YES,URI="music-abc.m3u8"', master)
        self.assertIn('AUDIO="music"\nsnow-night-dash.m3u8', master)

    def test_different_loop_lengths_end_together(self):
        with patch.object(sky_loop, "HOURS", 1):
            for tail in (0.1, 2.021333, 3.033333):
                playlist = sky_loop.endless(f"#EXTINF:4,\na.ts\n#EXTINF:{tail},\nb.ts\n")
                self.assertIn("a.ts?pass=1", playlist)
                total = sum(map(float, re.findall(r"#EXTINF:([0-9.]+),", playlist)))
                self.assertGreaterEqual(total, 3600)
                self.assertLess(total, 3605)

    def test_fallback_when_encoder_is_unavailable(self):
        track = Path("example.mp3")
        with tempfile.TemporaryDirectory() as tmp, patch.object(dashboard_music, "ROOT", Path(tmp)), \
                patch.object(dashboard_music, "PLAYLISTS", {}), \
                patch.object(dashboard_music, "configured_tracks", return_value={track.name: track}), \
                patch.object(dashboard_music, "soundtrack", side_effect=ImportError):
            (Path(tmp) / "music.local.json").write_text('{"tracks": ["example.mp3"]}')
            dashboard_music.load()
            self.assertIsNone(dashboard_music.PLAYLISTS["day"].audio)
            self.assertEqual(dashboard_music.PLAYLISTS["day"].tracks, {track.name: track})

    def test_encode_and_repeat(self):
        try:
            import imageio_ffmpeg
        except ImportError:
            self.skipTest("Optional music dependency imageio-ffmpeg is missing")
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        with tempfile.TemporaryDirectory() as tmp, patch.object(dashboard_music, "CACHE", Path(tmp)):
            names = ["first.mp3", "second.mp3"]
            for index, name in enumerate(names):
                subprocess.run([ffmpeg, "-loglevel", "error", "-f", "lavfi", "-i",
                                f"sine=frequency={440 * (index + 1)}:sample_rate=48000:duration=3",
                                "-ac", "2", str(Path(tmp) / name)], check=True)
            playlist = dashboard_music.soundtrack(names)
            self.assertEqual(playlist, dashboard_music.soundtrack(names))
            self.assertNotEqual(playlist, dashboard_music.soundtrack(names[::-1]))
            rows = sky_loop.segments(playlist.read_text())
            self.assertAlmostEqual(sum(seconds for seconds, _ in rows), 6, delta=0.1)
            chunks = [(playlist.parent / name).read_bytes() for _, name in rows]
            repeated = [sky_loop.moved(data, 1, playlist, sky_loop.AAC_TICKS) for data in chunks]
            self.assertNotEqual(repeated[0], chunks[0])
            decoded = subprocess.run([ffmpeg, "-loglevel", "error", "-xerror", "-i", "pipe:0",
                                      "-ac", "1", "-ar", "48000", "-f", "s16le", "pipe:1"],
                                     input=b"".join(chunks + repeated), capture_output=True, check=True)
            self.assertAlmostEqual(len(decoded.stdout) / 96000, 12, delta=0.2)
            self.assertTrue(any(decoded.stdout))
