"""Check that feeds update independently and that the relay keeps strangers out. Uses no outside network."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import URLError

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import live_panel
import panel_art
import polymarket_us

CARD = [{"title": "A story"}]


class Visits(BaseHTTPRequestHandler):
    """A server that notes who called, and sends /away somewhere else."""

    def do_GET(self):
        self.server.seen.append(self.path)
        self.send_response(302 if self.path == "/away" else 200)
        self.send_header("Location", "/stolen")
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *_args):
        pass


class FeedTests(unittest.TestCase):
    def feeds(self):
        return live_panel.Feeds(Path("missing.json"))

    def test_a_stuck_feed_does_not_hold_up_the_rest(self):
        feeds, stuck = self.feeds(), threading.Event()
        self.addCleanup(stuck.set)
        names = ("ai_cards", "stock_cards", "crypto_cards", "market_news", "ai_news", "tech_news", "sports_news",
                 "local_news", "service_status", "fear_greed")
        with patch.multiple(live_panel, **{name: lambda *_args: CARD for name in names}, headlines=stuck.wait), \
                patch.object(polymarket_us, "load_session", return_value=None):
            feeds.refresh_once()
            for _ in range(100):
                if len(feeds.running) == 1:
                    break
                time.sleep(0.02)
            self.assertEqual(feeds.running, {"news"})
            self.assertEqual(feeds.data["marketnews"]["cards"], CARD)
            self.assertEqual(feeds.data["stocks"]["cards"], CARD)

    def test_a_failed_feed_keeps_recent_stories_and_retries_in_a_minute(self):
        feeds = self.feeds()
        feeds.update("tech", 600, lambda: CARD)
        with patch("builtins.print"):
            feeds.update("tech", 600, lambda: 1 / 0)
        self.assertEqual(feeds.data["tech"]["cards"], CARD)
        self.assertAlmostEqual(feeds.attempted["tech"] + 600, time.time() + 60, delta=5)
        feeds.data["tech"]["fetchedAt"] -= 1801
        feeds.update("tech", 600, list)
        self.assertNotIn("tech", feeds.data)

    def test_one_league_can_fail(self):
        def reply(url):
            if "nba" in url:
                raise OSError("down")
            team = {"team": {"abbreviation": "CHI"}}
            return {"events": [{"date": "2026-01-01T00:00Z", "competitions": [{"competitors": [team, team]}],
                                "status": {"type": {"state": "in", "shortDetail": "Q1"}}}]}
        with patch.object(live_panel, "get_json", reply):
            self.assertEqual([game["league"] for game in live_panel.scores(["nfl", "nba"])], ["NFL"])

    def test_mixed_news_is_newest_first(self):
        now = int(time.time())
        old = [{"title": "Old lead", "ts": now - 30_000}, {"title": "Older", "ts": now - 40_000}]
        new = [{"title": "Fresh", "ts": now - 60}, {"title": "Last week", "ts": now - 7 * 86400}]
        with patch.object(live_panel, "_safe_rss", lambda url, _source: {"a": old, "b": new, "down": []}[url]):
            rows = live_panel.mixed(("a", "A"), ("b", "B"), ("down", "C"))
        self.assertEqual([row["title"] for row in rows], ["Fresh", "Old lead", "Older"])


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), Visits)
        self.server.seen = []
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def test_only_known_devices(self):
        for address in ("127.0.0.1", "100.64.0.9", "192.0.2.5"):
            self.assertTrue(live_panel.trusted(address, "192.0.2.5"))
        for address in ("192.0.2.6", "10.0.0.9", "8.8.8.8", "not an address"):
            self.assertFalse(live_panel.trusted(address, "192.0.2.5"))

    def test_story_links_cannot_reach_the_home_network(self):
        with self.assertRaisesRegex(ValueError, "not a public address"):
            panel_art._fetch(self.url + "/router", 100)
        # A name that looked public a moment ago but now points home.
        home = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", self.server.server_port))]
        with patch.object(socket, "getaddrinfo", return_value=home), self.assertRaisesRegex(ValueError, "public"):
            panel_art._fetch("http://news.example/router", 100)
        for url in (Path(__file__).as_uri(), "ftp://127.0.0.1/file"):
            with self.assertRaises(URLError):
                panel_art._fetch(url, 100)
        self.assertEqual(self.server.seen, [])

    def test_signed_requests_do_not_follow_redirects(self):
        session = {"keyId": "example", "secretKey": "A" * 43 + "="}
        with patch.object(polymarket_us, "API", self.url):
            self.assertEqual(polymarket_us.signed_get(session, "/positions"), {})
            with self.assertRaises(URLError):
                polymarket_us.signed_get(session, "/away")
        self.assertEqual(self.server.seen, ["/positions", "/away"])

    def test_article_picture_replaces_a_broken_one(self):
        good = io.BytesIO()
        Image.new("RGB", (400, 300)).save(good, "PNG")

        def fetch(url, *_args, **_options):
            if url == "broken":
                raise OSError("404")
            return good.getvalue() if url == "article.png" else b"not a picture"
        with patch.object(panel_art, "_fetch", fetch), patch.object(panel_art, "page_image", return_value="article.png"):
            self.assertEqual(panel_art.picture("story", "broken").size, (400, 300))
        with patch.object(panel_art, "_fetch", fetch), self.assertRaises(OSError):
            panel_art.picture("story", "broken")   # the page offers nothing either

    def test_old_pictures_are_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, new = Path(tmp) / "old.png", Path(tmp) / "new.png"
            old.touch()
            new.touch()
            week = time.time() - 7 * 86400
            os.utime(old, (week, week))
            panel_art.Thumbs(Path(tmp)).prune()
            self.assertEqual(list(Path(tmp).iterdir()), [new])
