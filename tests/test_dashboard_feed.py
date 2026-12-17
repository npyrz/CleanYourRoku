"""The optional dashboard feed: its settings, and what the build puts in the zip."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_zip

RELAY = {"LIVE_PANEL_HOST": "192.0.2.10", "LIVE_PANEL_PORT": "8769", "LIVE_PANEL_TOKEN": "ab" * 24}
URL = "https://feed.example.com/dashboard"


class DashboardFeedTests(unittest.TestCase):
    def setUp(self):
        # Never read this computer's own .env or old relay settings.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        patcher = patch.object(build_zip, "load_env", lambda: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def config(self, **values):
        with patch.dict(os.environ, values, clear=True), patch.object(build_zip, "ROOT", self.tmp):
            return build_zip.live_panel_config()

    def test_off_unless_you_set_it(self):
        self.assertEqual(self.config(), b'{"endpoint": ""}')
        self.assertEqual(self.config(**RELAY, DASHBOARD_FEED_URL=" ", DASHBOARD_FEED_KEY=""),
                         json.dumps({"endpoint": f"http://192.0.2.10:8769/panel/{'ab' * 24}"}).encode())
        self.assertEqual(json.loads((ROOT / "source/live-panel.json").read_text()), {"endpoint": ""})

    def test_http_and_https_with_or_without_a_key(self):
        for url in (URL, "http://192.168.1.50:8770/dashboard", "http://mybox.local:8770/dashboard?list=today", "https://[2001:db8::1]/d"):
            for key in ("", "example-key_1.2~3+/="):
                got = json.loads(self.config(**RELAY, DASHBOARD_FEED_URL=url, DASHBOARD_FEED_KEY=key))
                self.assertEqual(got["feed"], {"url": url, "key": key})
                self.assertIn("/panel/", got["endpoint"])   # the relay is set separately
        self.assertEqual(json.loads(self.config(DASHBOARD_FEED_URL=URL)), {"endpoint": "", "feed": {"url": URL, "key": ""}})

    def test_mistakes_stop_the_build_without_showing_the_key(self):
        bad = [("", "hidden-key"), ("ftp://example.com/d", ""), ("example.com/dashboard", ""), ("https:///dashboard", ""),
               ("https://me:hidden-key@example.com/d", ""), ("https://example.com/a b", ""), ("https://example.com:99999/d", ""),
               ("https://example.com/d#hidden-key", ""), (URL, "Bearer hidden-key"), (URL, "hidden-key\r\nX-Other: 1"),
               ("http://8.8.8.8/dashboard", "hidden-key")]
        for url, key in bad:
            with self.subTest(url=url, key=key), self.assertRaises(ValueError) as caught:
                self.config(DASHBOARD_FEED_URL=url, DASHBOARD_FEED_KEY=key)
            self.assertNotIn("hidden-key", str(caught.exception))
        self.assertIn(b"8.8.8.8", self.config(DASHBOARD_FEED_URL="http://8.8.8.8/dashboard"))   # nothing to hide

    def test_package(self):
        (self.tmp / "source").mkdir()
        (self.tmp / "manifest").write_text("title=Test")
        shutil.copy(ROOT / "source/live-panel.json", self.tmp / "source")
        out = self.tmp / "build" / "cleanyourroku.zip"

        def build(**values):
            with patch.dict(os.environ, values, clear=True), patch.object(build_zip, "ROOT", self.tmp), \
                    patch.object(build_zip, "OUT", out), patch.object(build_zip, "home", dict), patch("builtins.print"), \
                    patch.object(build_zip, "files", lambda: [self.tmp / "manifest", self.tmp / "source/live-panel.json"]):
                build_zip.main()
            with zipfile.ZipFile(out) as z:
                return json.loads(z.read("source/live-panel.json"))

        self.assertEqual(build(), {"endpoint": ""})
        self.assertEqual(build(DASHBOARD_FEED_URL=URL, DASHBOARD_FEED_KEY="example")["feed"], {"url": URL, "key": "example"})
        good = out.read_bytes()
        with self.assertRaises(ValueError):
            build(DASHBOARD_FEED_URL="nonsense")
        self.assertEqual(out.read_bytes(), good)   # a mistake leaves the last good zip alone


if __name__ == "__main__":
    unittest.main()
