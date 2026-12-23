"""Check that feeds update independently and that the relay keeps strangers out. Uses no outside network."""
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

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


def market(name, price, token, volume=0, **extra):
    """A made-up Polymarket market: a Yes/No outcome, or a game when name is a pair of teams."""
    game = isinstance(name, tuple)
    return {"outcomes": json.dumps(name if game else ["Yes", "No"]), "outcomePrices": json.dumps([str(price), str(1 - price)]),
            "groupItemTitle": "" if game else name, "sportsMarketType": "moneyline" if game else None, "spread": 0.01,
            "clobTokenIds": json.dumps([token, token + "-no"]), "active": True, "volume24hr": volume, **extra}


class OddsTests(unittest.TestCase):
    """Live odds, with made-up teams and prices."""

    def cards(self, listed, events, offers):
        def reply(url):
            if "/tags/slug/" in url:
                return {"id": 1}
            if "/markets?" in url:
                return listed
            return events[url.rsplit("/", 1)[1]]
        with patch.object(live_panel, "get_json", reply), patch.object(live_panel, "live_offers", lambda _markets: offers), \
                patch.dict(live_panel.BUSY, clear=True), patch.dict(live_panel.TAG_IDS, clear=True):
            return {row["event"]: row["odds"] for row in live_panel.polymarket_cards(["nfl"])}

    def test_favourites_come_from_every_outcome(self):
        cup = [{"id": "7", "title": "Cup winner"}]
        everyone = [market("Long Shot", 0.02, "a"), market("Second", 0.2, "b"), market("Leader", 0.6, "c"),
                    market("Team A", 0.5, "d", active=False), market("Other", 0.5, "e", spread=1)]
        listed = [market("Long Shot", 0.02, "a", 900, events=cup)]
        self.assertEqual(self.cards(listed, {"7": {"markets": everyone}}, None), {"Cup winner": "Leader 60%  ·  Second 20%"})
        # The order book is newer than the list, so it decides who leads.
        self.assertEqual(self.cards(listed, {"7": {"markets": everyone}}, {"a": (0.01, 0.03), "b": (0.54, 0.56), "c": (0.29, 0.31)}),
                         {"Cup winner": "Second 55%  ·  Leader 30%"})
        # Better no card than a long shot shown as the favourite.
        self.assertEqual(self.cards(listed, {}, None), {})

    def test_finished_games_are_left_out(self):
        listed = [market(("Reds", "Blues"), 0.9995, "over", events=[{"id": "1", "title": "Reds vs. Blues"}]),
                  market(("Golds", "Greens"), 0.9, "ended", events=[{"id": "2", "title": "Golds vs. Greens"}]),
                  market(("Cats", "Dogs"), 0.4, "on", events=[{"id": "3", "title": "Cats vs. Dogs"}]),
                  market(("Owls", "Bats"), 0.3, "thin", events=[{"id": "4", "title": "Owls vs. Bats"}])]
        self.assertEqual(self.cards(listed, {}, {"over": (0.999, 1), "ended": (0.95, 0), "on": (0.24, 0.26), "thin": (0.1, 0.9)}),
                         {"Cats vs. Dogs": "Dogs 75%  ·  Cats 25%", "Owls vs. Bats": "Bats 70%  ·  Owls 30%"})


class BetTests(unittest.TestCase):
    """Polymarket US positions, with made-up bets."""

    BOOKS = {"cats": {"bids": [{"px": {"value": "0.40"}, "qty": "100"}, {"px": {"value": "0.50"}, "qty": "100"}]},
             "dogs": {"offers": [{"px": {"value": "0.20"}, "qty": "500"}]},
             "thin": {"bids": [{"px": {"value": "0.50"}, "qty": "5"}]}}

    def book(self, path):
        return {"marketData": self.BOOKS[path.split("/")[3]]}

    def test_cash_out_sells_to_the_best_buyers_and_pays_the_fee(self):
        with patch.object(polymarket_us, "public_get", self.book):
            self.assertEqual(polymarket_us.cash_out("cats", 150), 67.43)   # 100 at 50c, 50 at 40c, less $2.57
            self.assertEqual(polymarket_us.cash_out("dogs", -100), 78.89)  # a No is bought back: 100 at 80c, less $1.11
            self.assertIsNone(polymarket_us.cash_out("thin", 150))

    def test_bets_show_cash_out_and_the_total_shows_last_price(self):
        def bet(size, cost, last):
            return {"netPositionDecimal": str(size), "cost": {"value": str(cost)}, "cashValue": {"value": str(last)},
                    "costPerShare": {"value": "0.30"}, "marketMetadata": {"title": "Cup winner", "outcome": "Yes"}}
        replies = {"/v1/portfolio/positions": {"positions": {"cats": bet(150, 50, 75), "thin": bet(150, 50, 60)}},
                   "/v1/account/balances": {"balances": [{"currentBalance": 5}]}}
        with patch.object(polymarket_us, "signed_get", lambda _session, path: replies[path]), \
                patch.object(polymarket_us, "public_get", self.book), patch.object(polymarket_us, "market_name", str.title):
            total, cats, thin = polymarket_us.position_cards({})
        self.assertEqual((total["value"], total["pnl"]), ("$140.00", 27.43))
        self.assertEqual((cats["sym"], cats["value"], cats["pnl"], cats["line"]), ("Cats", "$67.43", 17.43, "150.0 sh  30c -> 50c"))
        self.assertEqual(thin["value"], "$60.00")   # not enough buyers to price a sale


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


class ViewerTests(unittest.TestCase):
    """The real server, told that each request came from the address under test."""
    TV, HOST, TOKEN = "192.0.2.20", "192.0.2.10", "ab" * 24

    def setUp(self):
        test, ready = self, threading.Event()
        self.caller, self.feeds = "127.0.0.1", None

        class Server(ThreadingHTTPServer):
            def get_request(self):
                connection, (_, port) = super().get_request()
                return connection, (test.caller, port)

            def serve_forever(self):
                test.server = self
                ready.set()
                super().serve_forever(0.02)

        def note(feeds):
            self.feeds = feeds

        settings = dict(LIVE_PANEL_HOST=self.HOST, LIVE_PANEL_BIND="127.0.0.1", ROKU_IP=self.TV, LIVE_PANEL_TOKEN=self.TOKEN, LIVE_PANEL_PORT="0")
        self.music = {"QUEUES": {}, "RECENT": live_panel.dashboard_music.deque(), "LAST_MP3": [""]}
        for patcher in (patch.dict(os.environ, settings, clear=True), patch.object(sys, "argv", ["live_panel.py", "--config", "missing.json"]),
                        patch.object(live_panel, "ThreadingHTTPServer", Server), patch.object(live_panel.Feeds, "refresh", note),
                        patch.object(live_panel.dashboard_music, "load"), patch.object(live_panel, "watch_home"),
                        patch.object(live_panel, "print", create=True), patch.object(live_panel.polymarket_us, "load_session", return_value=None),
                        patch.multiple(live_panel.dashboard_music, **self.music)):
            patcher.start()
            self.addCleanup(patcher.stop)
        relay = threading.Thread(target=live_panel.main, daemon=True)
        relay.start()
        self.assertTrue(ready.wait(5))
        self.addCleanup(relay.join, 5)
        self.addCleanup(self.server.shutdown)
        while self.feeds is None:
            time.sleep(0.01)

    def ask(self, caller, query="", token=TOKEN, data=None):
        """(status, whether it counted as a viewer)"""
        self.caller, self.feeds.last_viewed = caller, 0.0
        self.feeds.wake.clear()
        url = f"http://127.0.0.1:{self.server.server_port}/panel/{token}{query}"
        try:
            with urlopen(url, data=data, timeout=5) as reply:
                self.assertIn("serverTime", json.load(reply))
                status = reply.status
        except HTTPError as error:
            error.close()
            status = error.code
        self.assertEqual(self.feeds.wake.is_set(), self.feeds.last_viewed > 0)
        return status, self.feeds.last_viewed > 0

    def test_without_the_opt_in_only_the_tv_counts(self):
        self.assertEqual(self.ask(self.TV), (200, True))
        for caller in ("127.0.0.1", self.HOST, "100.64.0.9"):
            self.assertEqual(self.ask(caller), (200, False), caller)
        self.assertEqual(self.ask("192.0.2.99"), (404, False))

    def test_the_opt_in_counts_only_from_this_computer(self):
        ask = "?viewer=dashboard"
        self.assertEqual(self.ask("127.0.0.1", ask), (200, True))
        for caller in (self.HOST, "100.64.0.9"):
            self.assertEqual(self.ask(caller, ask), (200, False), caller)
        self.assertEqual(self.ask("192.0.2.99", ask), (404, False))
        self.assertEqual(self.ask("127.0.0.1", ask, token="cd" * 24), (404, False))
        self.assertEqual(self.ask("127.0.0.1", ask, data=b"{}"), (404, False))   # nothing to write to
        for other in ("?viewer=", "?viewer=tv", "?viewer=dashboard&more=1", "?dashboard"):
            self.assertEqual(self.ask("127.0.0.1", other), (200, False), other)

    def test_a_viewer_brings_the_paused_feeds_back_and_nothing_else(self):
        started = []
        with patch.object(live_panel.Feeds, "update", lambda _feeds, key, *_: started.append(key)):
            self.ask("127.0.0.1")
            self.feeds.refresh_once()
            time.sleep(0.1)
            paused = {"markets", "hn", "scores"}
            self.assertTrue(started)
            self.assertFalse(paused & set(started))
            self.ask("127.0.0.1", "?viewer=dashboard")
            self.feeds.refresh_once()
            time.sleep(0.1)
            self.assertLessEqual(paused, set(started))
        self.assertEqual(self.music, {"QUEUES": {}, "RECENT": live_panel.dashboard_music.deque(), "LAST_MP3": [""]})
        live_panel.watch_home.assert_not_called()


# What an onn. Roku TV (OS 16.0.4) answered at /query/active-app, with the names of its apps changed. Except the
# last two: "settings" is a guess at Roku's other screens, "waking" is the wake screen the relay already knew.
HOME_APP = '<app id="562859" type="home" version="26.40.12" ui-location="home">Roku Dynamic Menu</app>'
SCREENS = {
    "home": HOME_APP,
    "between": "<app>Roku</app>",   # after Home is pressed in an app, before Roku Home draws
    "screensaver": HOME_APP + '<screensaver id="1001" type="ssvr" version="1.0.0">A Screensaver</screensaver>',
    "voice": HOME_APP + '<voice-adapter id="173735" type="vadp" version="9.4.6">Roku Ecosystem</voice-adapter>',
    "launcher": '<app id="dev" type="appl" version="1.1.24" ui-location="dev">CleanYourRoku</app>',
    "app": '<app id="1002" type="appl" version="1.0.0" ui-location="1002">An App</app>',
    "nothing": "",
    "settings": '<app id="562859" type="home" version="26.40.12" ui-location="settings">Roku Dynamic Menu</app>',
    "waking": '<app id="native-ui" ui-location="27536">Roku</app>',
}


def screen(name):
    return live_panel.ElementTree.fromstring(f"<active-app>{SCREENS[name]}</active-app>")


class HomeWatchTests(unittest.TestCase):
    """Roku keeps the Home button, so the relay watches for its home screen and opens the launcher over it."""

    def setUp(self):
        self.now = 0.0
        self.watch = live_panel.HomeWatch(True, self.now)
        patcher = patch.object(live_panel, "print", create=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def see(self, name, mode="PowerOn", after=1):
        """Whether the launcher was opened."""
        self.now += after
        opens = self.watch.step(mode, screen(name) if name else None, self.now)
        if opens:
            self.watch.opened(self.now)
        return opens

    def arrive_home(self):
        self.assertTrue(self.see("home"))

    def open_and_show(self):
        self.arrive_home()
        self.assertFalse(self.see("home"))   # still starting
        for _ in range(4):
            self.assertFalse(self.see("launcher", after=0.5))

    def leave_for_roku_home(self):
        self.open_and_show()
        for _ in range(2):
            self.assertTrue(self.see("home"))
            self.assertFalse(self.see("launcher"))
        self.assertFalse(self.see("home"))   # the fourth

    def test_pressing_home_again_keeps_opening_the_launcher(self):
        self.open_and_show()
        for wait in (2, 3, 8, 2, 3, 20, 5, 5, 5, 5, 5):   # never four quick ones in a row
            self.assertTrue(self.see("home", after=wait), wait)
            self.assertFalse(self.see("launcher"))

    def test_home_from_the_launcher_opens_it_again(self):
        self.assertFalse(self.see("launcher"))
        self.arrive_home()
        self.assertFalse(self.see("launcher"))
        self.assertTrue(self.see("home", after=60))

    def test_home_from_any_app_opens_the_launcher(self):
        self.open_and_show()
        self.assertFalse(self.see("app"))
        self.assertTrue(self.see("between"))   # before Roku Home has even drawn

    def test_four_quick_presses_stay_on_roku_home_until_something_else_opens(self):
        self.leave_for_roku_home()
        for _ in range(30):
            self.assertFalse(self.see("home"))
        self.assertFalse(self.see("settings"))   # Roku's own screens keep the choice
        self.assertFalse(self.see("home"))
        self.assertFalse(self.see("app"))
        self.arrive_home()

    def test_opening_the_launcher_by_hand_ends_the_stay(self):
        self.leave_for_roku_home()
        self.assertFalse(self.see("launcher", after=30))
        self.assertTrue(self.see("home", after=30))

    def test_the_screensaver_and_the_wake_screen_are_left_alone(self):
        for name in ("screensaver", "waking", "nothing", None):
            self.assertFalse(self.see(name), name)
        self.assertTrue(self.see("voice"))   # listed every time Home appears

    def test_nothing_opens_while_the_tv_is_off_or_out_of_reach(self):
        self.assertFalse(self.see("home", mode="DisplayOff"))
        self.assertFalse(self.see("home", mode="DisplayOff"))
        self.assertFalse(self.see("home", mode=None, after=60))
        self.arrive_home()

    def test_turning_the_tv_off_forgets_the_stay(self):
        self.leave_for_roku_home()
        self.assertFalse(self.see("home", mode="DisplayOff", after=60))
        self.arrive_home()

    def test_a_launcher_that_will_not_open_is_tried_three_times(self):
        self.assertEqual(sum(self.see("home") for _ in range(60)), 3)
        self.assertFalse(self.see("app"))
        self.arrive_home()

    def test_a_refused_launch_is_asked_again_soon(self):
        self.arrive_home()
        self.watch.refused(self.now)
        self.assertFalse(self.see("home", after=0.1))
        self.assertTrue(self.see("home", after=0.5))
        self.assertFalse(self.see("launcher"))
        self.assertTrue(self.see("home", after=60))

    def test_without_every_press_only_a_wake_opens_it(self):
        self.watch = live_panel.HomeWatch(False, self.now)
        self.assertFalse(self.see("home"))
        self.assertFalse(self.see("home", mode="DisplayOff"))
        self.assertFalse(self.see("waking"))
        self.arrive_home()
        self.assertFalse(self.see("launcher"))
        self.assertFalse(self.see("home", after=30))
        self.assertFalse(self.see("home"))
        self.assertFalse(self.see(None, mode=None, after=40))
        self.assertFalse(self.see("app"))   # woke to something else
        self.assertFalse(self.see("home"))


class FakeRoku(BaseHTTPRequestHandler):
    """Shows the screens in server.screens one request at a time, the last one for good, can cut an answer
    short, and notes each launch."""

    def do_GET(self):
        if self.path == "/query/device-info":
            body = b"<device-info><power-mode>PowerOn</power-mode></device-info>"
        else:
            name = self.server.screens.pop(0) if len(self.server.screens) > 1 else self.server.screens[0]
            body = f"<active-app>{SCREENS[name]}</active-app>".encode()
        self.send_response(200)
        if self.server.cut_short:   # a chunk that never ends
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            self.wfile.write(b"%x\r\n" % len(body) + body[:10])
            self.server.cut_short = False
        else:
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        self.close_connection = True

    def do_POST(self):
        self.server.launches.append(self.path)
        if self.server.refuse:
            self.server.refuse = False
            self.send_error(503)
            return
        self.server.screens = ["launcher"]
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_args):
        pass


class WatchHomeTests(unittest.TestCase):
    def watch(self, screens, rounds, cut_short=False, refuse=False, clock=time.monotonic):
        """The launches the relay asked the fake TV for."""
        tv = HTTPServer(("127.0.0.1", 0), FakeRoku)
        tv.screens, tv.launches, tv.cut_short, tv.refuse = list(screens), [], cut_short, refuse
        threading.Thread(target=tv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(tv.server_close)
        self.addCleanup(tv.shutdown)
        left = iter(range(rounds))

        def sleep(_seconds):
            if next(left, None) is None:
                raise StopIteration

        real = live_panel.urlopen
        with patch.object(live_panel, "urlopen", lambda url, **kw: real(url.replace("192.0.2.20:8060", f"127.0.0.1:{tv.server_port}"), **kw)), \
                patch.object(live_panel, "print", create=True), self.assertRaises(StopIteration):
            live_panel.watch_home("192.0.2.20", True, sleep=sleep, clock=clock)
        self.assertFalse(tv.cut_short)
        return tv.launches

    def test_it_opens_the_launcher_through_the_tv_after_a_broken_answer(self):
        self.assertEqual(self.watch(["home"], 3, cut_short=True), ["/launch/dev"])

    def test_a_launch_the_tv_refuses_is_sent_again(self):
        seconds = iter(range(1000))
        self.assertEqual(self.watch(["home"], 4, refuse=True, clock=lambda: next(seconds)), ["/launch/dev"] * 2)

    def test_a_home_screen_passed_on_the_way_into_an_app_is_ignored(self):
        self.assertEqual(self.watch(["launcher", "home", "app"], 6), [])
        self.assertEqual(self.watch(["launcher", "between", "app"], 6), [])

    def test_home_pressed_in_an_app_opens_the_launcher_before_roku_home_draws(self):
        self.assertEqual(self.watch(["app", "between", "between", "home"], 3), ["/launch/dev"])
