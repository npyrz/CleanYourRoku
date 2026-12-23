#!/usr/bin/env python3
"""Serve read-only dashboard cards, pictures and the skyline video to one Roku on the home network.

Runs on any always-on Windows PC or laptop (docs/live-panel.md).
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from email.utils import parsedate_to_datetime
import html
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
from pathlib import Path
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from home_config import settings
from local_env import ROOT, env, load_env, zone

load_env()  # secrets come from the git-ignored .env or real environment variables
(ROOT / "build").mkdir(exist_ok=True)
if sys.stdout is None:   # pythonw has no console: keep notes since the last start in a file, start-up errors included
    sys.stdout = sys.stderr = open(ROOT / "build" / "live-panel.log", "w", encoding="utf-8", buffering=1)

import dashboard_music  # noqa: E402
import ai_usage  # noqa: E402
import panel_art  # noqa: E402
import polymarket_us  # noqa: E402
import sky_loop  # noqa: E402

MAX_BODY = 2_000_000
SYMBOLS = re.compile(r"[A-Z][A-Z0-9.-]{0,9}")
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) CleanYourRoku/1.3"
THUMBS = panel_art.Thumbs(ROOT / "build" / "thumbs")
VIDEO_DIR = ROOT / "build" / "video"      # made by scripts/make_skyline.py
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")


def read_url(url):
    with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=10) as response:
        data = response.read(MAX_BODY + 1)
    if len(data) > MAX_BODY:
        raise ValueError("Feed exceeded its response limit")
    return data


def get_json(url):
    return json.loads(read_url(url))


def stamp(timestamp):
    return datetime.fromtimestamp(timestamp).astimezone(zone()).strftime("%b %d, %I:%M %p")


def short_text(value, maximum=184):
    text = " ".join(str(value or "").split())
    return text if len(text) <= maximum else text[:maximum - 1].rstrip() + "…"


def card(title, detail, **extra):
    """One feed item. Extra fields (sym, price, change, pct, yes) let the dashboard draw tables."""
    row = {"title": short_text(title), "detail": short_text(detail, 130)}
    row.update({key: value for key, value in extra.items() if value is not None})
    return row


def codex_limits():
    exe = shutil.which("codex.exe") or shutil.which("codex")
    if not exe:
        raise RuntimeError("Codex CLI unavailable")
    proc = subprocess.Popen(
        [exe, "app-server", "--listen", "stdio://"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        text=True, encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    output = queue.Queue()
    def read():
        for line in proc.stdout:
            try:
                output.put(json.loads(line))
            except ValueError:
                continue
    threading.Thread(target=read, daemon=True).start()
    def send(payload):
        proc.stdin.write(json.dumps(payload) + "\n")
        proc.stdin.flush()
    def receive(request_id):
        deadline = time.monotonic() + 9
        while time.monotonic() < deadline:
            msg = output.get(timeout=max(0.01, deadline - time.monotonic()))
            if msg.get("id") == request_id:
                if "error" in msg:
                    raise RuntimeError("Codex rate limits unavailable")
                return msg.get("result") or {}
        raise TimeoutError("Codex app-server timed out")
    try:
        send({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "roku-live-panel", "version": "1.0"}}})
        receive(1)
        send({"method": "initialized"})
        send({"id": 2, "method": "account/rateLimits/read"})
        result = receive(2)
        limits = result.get("rateLimitsByLimitId") or {}
        return limits.get("codex") or result.get("rateLimits") or {}
    finally:
        proc.kill()
        proc.wait(timeout=3)


_live_limits = {"cards": [], "at": 0.0}


def ai_cards():
    """Claude and Codex allowance rings plus token and cost totals per provider, read fresh from the session logs."""
    try:
        usage = ai_usage.usage_cards(card=card)
    except Exception as exc:  # a bad log or price list must not take the allowance rings down with it
        print(f"ai usage: {type(exc).__name__}: {exc}", flush=True)
        usage = []
    limits = ai_usage.limit_cards(card=card)
    if "Codex" not in ai_usage.t3_limits():
        # Without T3 Code, ask the Codex CLI. That starts a process, so do it every 10 minutes; in
        # between, and where Codex isn't signed in, use what the newest Codex request recorded.
        if time.time() - _live_limits["at"] >= 600:
            _live_limits.update(cards=live_limit_cards(), at=time.time())
        if _live_limits["cards"]:
            limits = [item for item in limits if not item["label"].startswith("Codex ")] + _live_limits["cards"]
    return limits + usage


def live_limit_cards():
    try:
        limits = codex_limits()
        windows = [limits.get(key) or {} for key in ("primary", "secondary")]
        return [ai_usage.limit_card(card, "Codex", int(window["windowDurationMins"]), float(window["usedPercent"]), window.get("resetsAt"))
                for window in windows if window.get("windowDurationMins")]
    except (OSError, ValueError, RuntimeError, TimeoutError, queue.Empty, KeyError, TypeError, subprocess.SubprocessError):
        return []


TAG = re.compile(r"[a-z0-9-]{1,30}")


def market_odds(market, offers=None):
    """(outcome names, prices) for a market people are trading, or None.

    offers has the best (buy, sell) prices right now by token, or is None if they could not be read.
    Polymarket's lists can be five minutes old, so a market without offers has stopped trading since.
    """
    if market.get("closed") or market.get("active") is False or market.get("acceptingOrders") is False:
        return None
    try:
        names = json.loads(market.get("outcomes") or "[]")
        prices = [float(x) for x in json.loads(market.get("outcomePrices") or "[]")]
    except (ValueError, TypeError):
        return None
    if len(names) != len(prices) or not names or num(market.get("spread")) >= 0.5:   # no real offers: its "50%" means nothing
        return None
    if offers is not None and len(prices) == 2:
        buy, sell = offers.get(first_token(market), (0, 0))
        if not 0 < buy <= sell < 1:
            return None
        if sell - buy <= 0.1:   # the middle of a wide gap is not a price; keep the listed one
            prices = [(buy + sell) / 2, 1 - (buy + sell) / 2]
    return names, prices


def first_token(market):
    try:
        return json.loads(market.get("clobTokenIds") or "[]")[0]
    except (ValueError, TypeError, IndexError):
        return None


def undecided(price):
    """A finished game stays listed at 100% until it is paid out; that is a result, not odds."""
    return 0.01 <= round(price, 3) <= 0.99


def event_card(title, markets, volume, tag, offers=None):
    """A game shows both sides' odds; a multi-outcome event shows its two favourites."""
    picks = []
    for market in markets:
        odds = market_odds(market, offers)
        if not odds:
            continue
        names, prices = odds
        if names != ["Yes", "No"]:
            picks = list(zip(names, prices))   # a game's moneyline
            break
        picks.append((market.get("groupItemTitle") or market.get("question") or "Yes", prices[0]))
    picks = [(name, price) for name, price in picks if undecided(price)]
    if not title or not picks:
        return None
    picks.sort(key=lambda pick: pick[1], reverse=True)
    picks = picks[:2]
    line = "  ·  ".join(f"{short_text(name, 28)} {price:.0%}" for name, price in picks)
    vol = f"${volume / 1e6:,.1f}M 24h" if volume >= 1e6 else f"${volume / 1e3:,.0f}K 24h"
    label = tag.upper()
    return card(f"{label}: {title}", f"{line}  ·  {vol}  ·  Polymarket",
                tag=label, event=short_text(title, 90), odds=line, yes=round(picks[0][1] * 100), value=vol)


TAG_IDS = {}


def tag_id(tag):
    if tag not in TAG_IDS:
        TAG_IDS[tag] = int(get_json(f"https://gamma-api.polymarket.com/tags/slug/{quote(tag)}")["id"])
    return TAG_IDS[tag]


BUSY = {}   # category -> (when it was read, its busiest events)


def busy_events(tag):
    """A category's busiest events by 24h volume. Read every five minutes, as often as Polymarket renews the list.

    Uses /markets filtered by tag (about 100 KB) rather than /events, whose game
    entries carry hundreds of prop markets each (several MB per request).
    """
    when, events = BUSY.get(tag, (0, []))
    if time.time() - when < 300:
        return events
    markets = get_json(f"https://gamma-api.polymarket.com/markets?tag_id={tag_id(tag)}&active=true"
                       "&closed=false&limit=40&order=volume24hr&ascending=false")
    groups = {}
    for market in markets:
        if market.get("sportsMarketType") not in (None, "", "moneyline"):
            continue   # skip spreads, totals and player props
        event = (market.get("events") or [{}])[0]
        group = groups.setdefault(event.get("id") or market.get("id"), {
            "id": event.get("id"), "title": event.get("title") or market.get("question"),
            "volume": float(event.get("volume24hr") or 0), "markets": []})
        group["markets"].append(market)
        group["volume"] = max(group["volume"], float(market.get("volume24hr") or 0))
    events = []
    for group in groups.values():
        first = group["markets"][0]
        if group["id"] and not first.get("sportsMarketType") and (market_odds(first) or [[]])[0] == ["Yes", "No"]:
            # The list only has the outcomes that traded most today, and those are often long
            # shots. Read them all, or leave the event out: part of it would name a wrong favourite.
            group["markets"] = _safe(favourites, group["id"])
        if event_card(group["title"], group["markets"], group["volume"], tag):
            events.append(group)
        if len(events) == 4:   # one more than is shown, in case a game ends before the next read
            break
    BUSY[tag] = (time.time(), events)
    return events


def favourites(event_id):
    """The six likeliest outcomes of an event, so a lead can change between two reads."""
    rows = []
    for market in get_json(f"https://gamma-api.polymarket.com/events/{int(event_id)}")["markets"]:
        names, prices = market_odds(market) or ([], [])
        if names == ["Yes", "No"] and undecided(prices[0]):
            rows.append((prices[0], market))
    rows.sort(key=lambda row: row[0], reverse=True)
    return [market for _, market in rows[:6]]


def live_offers(markets):
    """The best (buy, sell) prices for each market now, by token, from the order book. None if it did not answer."""
    body = json.dumps([{"token_id": token, "side": side} for token in map(first_token, markets) if token
                       for side in ("BUY", "SELL")]).encode()
    request = Request("https://clob.polymarket.com/prices", data=body,
                      headers={"User-Agent": USER_AGENT, "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=10) as response:
            return {token: (num(sides.get("BUY")), num(sides.get("SELL")))
                    for token, sides in json.loads(response.read(MAX_BODY)).items()} or None
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        print(f"live odds: {type(exc).__name__}", flush=True)
        return None


def polymarket_cards(tags):
    """The top events in each chosen category (NFL, NBA, crypto...) at their current prices, interleaved."""
    with ThreadPoolExecutor(max_workers=4) as pool:
        found = list(pool.map(lambda tag: _safe(busy_events, tag), tags))
    offers = live_offers([market for events in found for event in events for market in event["markets"]])
    groups = []
    for tag, events in zip(tags, found):
        cards = [event_card(event["title"], event["markets"], event["volume"], tag, offers) for event in events]
        groups.append([row for row in cards if row][:3])
    cards = []
    for i in range(3):
        cards.extend(group[i] for group in groups if len(group) > i)
    return cards[:10]


def _safe(fetch, arg):
    try:
        return fetch(arg)
    except (OSError, ValueError, KeyError, TypeError):
        return []


def pick_tags(config):
    raw = config.get("polymarket", ["nfl", "nba", "nhl", "crypto"])
    if not isinstance(raw, list):
        raw = ["nfl", "nba", "nhl", "crypto"]
    return list(dict.fromkeys(t.lower() for t in raw if isinstance(t, str) and TAG.fullmatch(t.lower())))[:6]


WALLET = re.compile(r"0x[0-9a-fA-F]{40}")


def num(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def polymarket_positions(wallet):
    """Your open Polymarket positions (public Data API v2, read-only, no key)."""
    base = "https://data-api.polymarket.com/v2"
    page = get_json(f"{base}/positions?user={wallet}&status=OPEN&limit=12&sort_by=CURRENT_VALUE"
                    "&sort_direction=DESC&filter_type=CASH&filter_amount=0.5")
    rows = page.get("data") if isinstance(page, dict) else None
    if not isinstance(rows, list):
        raise ValueError("Unexpected positions reply")
    try:
        total = num(get_json(f"{base}/value?user={wallet}")["data"]["value"])
    except (OSError, ValueError, KeyError, TypeError):
        total = sum(num(p.get("current_value")) for p in rows if isinstance(p, dict))
    pnl_total = 0.0
    cards = []
    for p in rows:
        if not isinstance(p, dict) or not p.get("title"):
            continue
        size, avg, now = num(p.get("current_size")), num(p.get("avg_price")), num(p.get("current_price"))
        value, pnl, pct = num(p.get("current_value")), num(p.get("unrealized_pnl")), num(p.get("percent_pnl"))
        pnl_total += pnl
        outcome = short_text(p.get("outcome") or "", 20)
        cards.append(card(f"{outcome}: {p['title']}",
                          f"{size:,.1f} sh @ {avg * 100:.0f}c -> {now * 100:.0f}c  ·  {pnl:+,.2f} USD ({pct:+.0f}%)",
                          sym=outcome, event=short_text(p["title"], 90), value=f"${value:,.2f}",
                          pnl=round(pnl, 2), pct=round(pct), line=f"{size:,.1f} sh  {avg * 100:.0f}c -> {now * 100:.0f}c"))
    summary = card(f"Polymarket portfolio ${total:,.2f}", f"{len(cards)} open positions  ·  unrealized {pnl_total:+,.2f} USD",
                   kind="summary", value=f"${total:,.2f}", pnl=round(pnl_total, 2))
    return [summary] + cards


def hacker_news():
    ids = get_json("https://hacker-news.firebaseio.com/v0/topstories.json")[:10]
    def one(item_id):
        try:
            item = get_json(f"https://hacker-news.firebaseio.com/v0/item/{int(item_id)}.json")
        except (OSError, ValueError, TypeError):
            return None
        if not isinstance(item, dict) or not item.get("title"):
            return None
        points, comments = int(item.get("score") or 0), int(item.get("descendants") or 0)
        return card(item["title"], f"Hacker News · {points} points · {comments} comments", src="Hacker News",
                    ts=int(item.get("time") or 0) or None, link=item.get("url"), meta=f"{points} points")
    with ThreadPoolExecutor(max_workers=5) as pool:
        return [row for row in pool.map(one, ids) if row]


def fear_greed():
    row = get_json("https://api.alternative.me/fng/?limit=1")["data"][0]
    score = int(row["value"])
    return [card(f"Crypto Fear & Greed: {score} ({row['value_classification']})", "alternative.me · daily",
                 value=str(score), label=str(row["value_classification"]))]


STOCK_NAMES = {"SPY": "S&P 500", "QQQ": "Nasdaq 100", "DIA": "Dow Jones", "IWM": "Russell 2000", "GOOGL": "Alphabet",
               "META": "Meta", "AAPL": "Apple", "MSFT": "Microsoft", "NVDA": "NVIDIA", "TSLA": "Tesla", "AMZN": "Amazon"}
COIN_NAMES = {"BTC": "Bitcoin", "ETH": "Ethereum", "SOL": "Solana", "XRP": "XRP", "DOGE": "Dogecoin"}


def stock_cards(symbols):
    def one(symbol):
        try:
            reply = get_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol, safe='')}?interval=5m&range=1d")
            result = reply["chart"]["result"][0]
            meta = result["meta"]
            price = float(meta["regularMarketPrice"])
            updated = int(meta["regularMarketTime"])
            prev = meta.get("chartPreviousClose") or meta.get("previousClose")
            change = round((price / float(prev) - 1) * 100, 2) if prev else None
            move = f"  ·  {change:+.2f}%" if change is not None else ""
            try:
                closes = result["indicators"]["quote"][0]["close"]
                spark = panel_art.spark(symbol, closes, float(prev) if prev else None, (change or 0) >= 0)
            except (KeyError, IndexError, TypeError, ValueError):
                spark = None
            name = STOCK_NAMES.get(symbol) or short_text(meta.get("shortName") or symbol, 18)
            # The dashboard reads the time from the front of the detail line.
            return card(f"{symbol}  ·  ${price:,.2f}{move}", f"{stamp(updated)}  ·  {name}  ·  Yahoo Finance, may be delayed",
                        sym=symbol, name=name, price=f"{price:,.2f}", change=change, spark=spark)
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            return None
    with ThreadPoolExecutor(max_workers=4) as pool:
        return [row for row in pool.map(one, symbols) if row]


def crypto_cards(symbols):
    def one(symbol):
        base = f"https://api.exchange.coinbase.com/products/{quote(symbol, safe='')}-USD"
        try:
            stats = get_json(f"{base}/stats")
            price = float(stats["last"])
            opened = float(stats["open"])
            change = round((price / opened - 1) * 100, 2) if opened else None
        except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError):
            return None
        try:  # newest first: [time, low, high, open, close, volume]
            candles = get_json(f"{base}/candles?granularity=900")[:96]
            spark = panel_art.spark(symbol, [c[4] for c in reversed(candles)], opened, (change or 0) >= 0)
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            spark = None
        decimals = 2 if price >= 1 else 4
        move = f"  ·  {change:+.2f}% in 24h" if change is not None else ""
        return card(f"{COIN_NAMES.get(symbol, symbol)}  ·  ${price:,.{decimals}f}{move}", f"Coinbase  ·  {stamp(time.time())}",
                    sym=symbol, name=COIN_NAMES.get(symbol, symbol), price=f"{price:,.{decimals}f}", change=change, spark=spark)
    with ThreadPoolExecutor(max_workers=4) as pool:
        return [row for row in pool.map(one, symbols) if row]


ATOM = "{http://www.w3.org/2005/Atom}"
MEDIA = "{http://search.yahoo.com/mrss/}"
IMG_TAG = re.compile(r"""<img\b[^>]*?\bsrc\s*=\s*["'](https?://[^"']+)["']""", re.I)


def rss_image(item):
    """A picture named in the feed itself, if there is one."""
    for tag in (f"{MEDIA}content", f"{MEDIA}thumbnail", "enclosure"):
        for node in item.iter(tag):
            url, kind = node.get("url") or "", (node.get("type") or "") + (node.get("medium") or "")
            if url.startswith("http") and (tag.endswith("thumbnail") or "image" in kind or re.search(r"\.(jpe?g|png|webp)", url, re.I)):
                return url
    for node in item:
        if node.tag.endswith(("encoded", "description", "content", "summary")) and node.text:
            found = IMG_TAG.search(node.text)
            if found and "tracking" not in found.group(1) and "pixel" not in found.group(1):
                return html.unescape(found.group(1))
    return None


def news_card(title, source, when=None, link=None, image=None):
    """A headline with its source, time (epoch seconds, so the TV can show "12m ago") and picture name."""
    detail = f"{source} · {stamp(when)}" if when else source
    return card(html.unescape(title), detail, src=source, ts=int(when) if when else None, link=link, pic=image)


def rss(url, source, limit=10):
    root = ElementTree.fromstring(read_url(url))
    cards = []
    for item in root.findall("./channel/item") or root.findall(f"{ATOM}entry"):
        title = item.findtext("title") or item.findtext(f"{ATOM}title")
        if not title or not title.strip():
            continue
        link = (item.findtext("link") or "").strip()
        if not link:
            node = item.find(f"{ATOM}link")
            link = node.get("href") if node is not None else None
        when = item.findtext("pubDate") or item.findtext(f"{ATOM}published") or item.findtext(f"{ATOM}updated") or ""
        try:
            when = parsedate_to_datetime(when).timestamp()
        except (TypeError, ValueError):
            try:
                when = datetime.fromisoformat(when.strip().replace("Z", "+00:00")).timestamp()
            except ValueError:
                when = None
        cards.append(news_card(title, source, when, link, rss_image(item)))
        if len(cards) == limit:
            break
    return cards


# Press-release reports that fill stock feeds without saying anything.
FILLER = re.compile(r"market (?:size|forecast|report|research|to (?:grow|reach|hit))|key players|\bCAGR\b|shareholder alert|class action|law (?:firm|offices)", re.I)


def mixed(*feeds, limit=12, hours=72):
    """Several feeds in one list: an even share of stories from each, newest first. A feed that fails is skipped."""
    with ThreadPoolExecutor(max_workers=len(feeds)) as pool:
        lists = list(pool.map(lambda feed: _safe_rss(*feed), feeds))
    oldest = time.time() - hours * 3600
    lists = [[row for row in rows if (row.get("ts") or oldest) >= oldest and not FILLER.search(row["title"])] for rows in lists]
    if not any(lists):
        raise ValueError("no stories")
    out, seen = [], set()
    for i in range(max(map(len, lists))):
        for rows in lists:
            if i < len(rows) and rows[i]["title"].lower() not in seen:
                seen.add(rows[i]["title"].lower())
                out.append(rows[i])
    return sorted(out[:limit], key=lambda row: row.get("ts") or 0, reverse=True)


def _safe_rss(url, source):
    try:
        return rss(url, source)
    except (OSError, ValueError, ElementTree.ParseError):
        return []


def headlines():
    return rss("https://feeds.npr.org/1001/rss.xml", "NPR")


def ai_news():
    return rss("https://techcrunch.com/category/artificial-intelligence/feed/", "TechCrunch")


def tech_news():
    return mixed(("https://www.theverge.com/rss/index.xml", "The Verge"),
                 ("https://feeds.arstechnica.com/arstechnica/index", "Ars Technica"),
                 ("https://www.cnbc.com/id/19854910/device/rss/rss.html", "CNBC Tech"))


def market_news(symbols):
    """Business headlines, plus stories about the stocks on your watchlist."""
    watch = quote(",".join(symbols[:8]), safe=",")
    return mixed(("https://www.cnbc.com/id/10000664/device/rss/rss.html", "CNBC"),
                 (f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={watch}&region=US&lang=en-US", "Yahoo Finance"),
                 ("https://www.cnbc.com/id/20910258/device/rss/rss.html", "CNBC Economy"),
                 ("https://www.cnbc.com/id/15839135/device/rss/rss.html", "CNBC Earnings"))


def sports_news():
    return mixed(("https://www.espn.com/espn/rss/news", "ESPN"),
                 ("https://www.espn.com/espn/rss/nfl/news", "ESPN NFL"),
                 ("https://www.espn.com/espn/rss/nba/news", "ESPN NBA"))


PROFILE = settings()
CITY = PROFILE.get("location", {}).get("city", "Chicago")


def local_news():
    if PROFILE.get("localFeed"):
        return rss(PROFILE["localFeed"], CITY)
    if CITY == "Chicago":
        return rss("https://blockclubchicago.org/feed/", "Block Club Chicago")
    return rss("https://news.google.com/rss/search?q=" + quote(CITY + " local news"), CITY)


NEWS_FEEDS = ("marketnews", "ainews", "tech", "sports", "local", "news", "hn")


def with_pictures(cards, count=5):
    """Swap each story's link for the name of its thumbnail, once the relay has one ready.

    Only the first few stories are looked up: those are the ones shown large.
    """
    out = []
    for i, item in enumerate(cards):
        row = {key: value for key, value in item.items() if key not in ("link", "pic")}
        if i < count and (item.get("link") or item.get("pic")):
            name = THUMBS.name(item.get("link"), item.get("pic"))
            if name:
                row["img"] = name
        out.append(row)
    return out


SCORE_LEAGUES = {
    "nfl": ("football/nfl", "NFL"),
    "nba": ("basketball/nba", "NBA"),
    "nhl": ("hockey/nhl", "NHL"),
    "mlb": ("baseball/mlb", "MLB"),
    "cbb": ("basketball/mens-college-basketball", "CBB"),
    "cfb": ("football/college-football", "CFB"),
}
# Teams shown first; college games only appear when one of these plays (there are hundreds).
HOME_TEAMS = set(PROFILE.get("teams", ["CHI", "CHW", "CHC", "ILL", "NU", "DEP", "LUC"] if CITY == "Chicago" else []))


def scores(leagues):
    """Today's games from ESPN's public scoreboard: live first, then your teams, then upcoming, then finals."""
    def one(code):
        path, label = SCORE_LEAGUES[code]
        reply = get_json(f"https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard")
        games = []
        for event in reply.get("events", []):
            try:
                comp = event["competitions"][0]
                state = event["status"]["type"]["state"]          # pre, in, post
                status = event["status"]["type"]["shortDetail"]
                teams = sorted(comp["competitors"], key=lambda t: t.get("homeAway") != "away")
                abbr = [t["team"]["abbreviation"] for t in teams]
                start = datetime.fromisoformat(event["date"].replace("Z", "+00:00")).astimezone(zone())
            except (KeyError, IndexError, TypeError, ValueError):
                continue
            age = time.time() - start.timestamp()
            if state == "post" and age > 36 * 3600:
                continue   # ESPN keeps last Sunday's finals up all week
            mine = bool(HOME_TEAMS.intersection(abbr))
            if code in ("cbb", "cfb") and not mine:
                continue
            if state == "pre":
                line = f"{abbr[0]} @ {abbr[1]}"
                # ESPN's text is Eastern; show the start in the dashboard's own time zone
                status = start.strftime("%I:%M %p").lstrip("0")
            else:
                line = f"{abbr[0]} {teams[0].get('score', '')}  {abbr[1]} {teams[1].get('score', '')}"
            # Live games, then tonight's and your teams' next ones, then fresh finals, then the rest of the week.
            rank = {"in": 0, "pre": 2 if age > -18 * 3600 else 6, "post": 4}.get(state, 8) - (1 if mine else 0)
            if mine and state == "pre":
                rank = 1
            order = (rank, age if state == "post" else -age)
            sides = []
            for team in teams:
                info = team["team"]
                logo = str(info.get("logo") or "")   # below: ESPN's version for dark backgrounds
                sides.append({"abbr": info["abbreviation"], "name": short_text(info.get("shortDisplayName") or info["abbreviation"], 16),
                              "score": str(team.get("score") or "") if state != "pre" else "",
                              "record": (team.get("records") or [{}])[0].get("summary") or "",
                              "win": bool(team.get("winner")),
                              "logo": ("https://a.espncdn.com/combiner/i?img=" + quote(logo.split(".com", 1)[1].replace("/500/", "/500-dark/")) + "&w=120&h=120")
                                      if logo.startswith("https://a.espncdn.com/i/") else ""})
            day = ""
            if state == "pre":
                days = (start.date() - datetime.now(zone()).date()).days
                day = "Today" if days == 0 else "Tomorrow" if days == 1 else start.strftime("%a")
            networks = [n for b in comp.get("broadcasts") or [] for n in b.get("names") or []]
            games.append((order, card(f"{label}: {line}  ·  {status}", f"{label}  ·  ESPN scoreboard",
                                      league=label, sym=line, status=status, state=state, mine=mine, day=day,
                                      tv=short_text(networks[0], 14) if networks else "", away=sides[0], home=sides[1])))
        return games
    with ThreadPoolExecutor(max_workers=len(leagues) or 1) as pool:
        games = [g for batch in pool.map(lambda code: _safe(one, code), leagues) for g in batch]
    return [c for _, c in sorted(games, key=lambda g: g[0])][:40]


STATUS_PAGES = {"Claude": "https://status.claude.com", "OpenAI": "https://status.openai.com",
                "GitHub": "https://www.githubstatus.com"}


def service_status():
    """Is anything you rely on down? Each service's public Statuspage summary."""
    def one(item):
        name, base = item
        try:
            status = get_json(f"{base}/api/v2/status.json")["status"]
            level = {"none": "ok", "minor": "minor", "major": "major", "critical": "major"}.get(status.get("indicator"), "minor")
            return card(f"{name}: {status.get('description', '')}", f"{base.split('//')[1]}  ·  {stamp(time.time())}",
                        sym=name, level=level)
        except (OSError, ValueError, KeyError, TypeError):
            return card(f"{name}: status unknown", base.split("//")[1], sym=name, level="unknown")
    with ThreadPoolExecutor(max_workers=3) as pool:
        return list(pool.map(one, STATUS_PAGES.items()))


def read_config(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def pick_leagues(config):
    raw = config.get("scores")
    if not isinstance(raw, list):
        raw = ["nfl", "nba", "nhl", "cbb"]
    return [code for code in dict.fromkeys(str(item).lower() for item in raw) if code in SCORE_LEAGUES]


def pick_symbols(config, key, default):
    raw = config.get(key, default)
    if not isinstance(raw, list):
        raw = default
    return list(dict.fromkeys(item.upper() for item in raw if isinstance(item, str) and SYMBOLS.fullmatch(item.upper())))[:12]


class Feeds:
    def __init__(self, config):
        self.config = config
        self.last_viewed = 0.0
        self.data = {}
        self.attempted = {}
        self.running = set()
        self.pushed_at = 0.0
        self.lock = threading.Lock()
        self.wake = threading.Event()
        # AI_USAGE=push: another PC sends the numbers, so never mix in this machine's own logs.
        self.push_only = env("AI_USAGE", "local").lower() == "push"
        self.kept = ROOT / "build" / "ai-usage-last.json"   # the last push survives a restart
        if self.push_only:
            last = read_config(self.kept)
            if isinstance(last.get("cards"), list) and isinstance(last.get("fetchedAt"), int):
                self.data["ai"] = last
                self.pushed_at = float(last["fetchedAt"])

    def result(self):
        with self.lock:
            data = dict(self.data)
        for key in NEWS_FEEDS:
            if key in data:
                data[key] = {**data[key], "cards": with_pictures(data[key]["cards"])}
        data["videos"] = videos()
        now = datetime.now(zone())
        data.update(dashboard_music.panel(now))
        data["serverTime"] = int(now.timestamp())
        return data

    def mark_viewed(self):
        """Someone is looking at the dashboard, so keep the feeds that pause without a viewer going."""
        with self.lock:
            idle = time.time() - self.last_viewed >= 120
            self.last_viewed = time.time()
        if idle:
            self.wake.set()   # the viewer just came back: fetch the paused feeds now, not in 15 seconds

    def push_usage(self, cards):
        """AI usage sent by `ai_usage.py --push` from the PC you code on, when this relay runs elsewhere."""
        with self.lock:
            self.pushed_at = time.time()
            self.data["ai"] = last = {"cards": cards, "fetchedAt": int(self.pushed_at)}
        try:
            self.kept.write_text(json.dumps(last), encoding="utf-8")
        except OSError as exc:
            print(f"ai usage: could not save ({type(exc).__name__})", flush=True)

    def refresh(self):
        pruned = 0.0
        while True:
            try:
                if time.time() - pruned >= 86400:
                    THUMBS.prune()
                    pruned = time.time()
                self.refresh_once()
            except Exception as exc:  # keep serving; one bad pass must not stop the loop
                print(f"refresh: {type(exc).__name__}: {exc}", flush=True)
            self.wake.wait(15)
            self.wake.clear()

    def refresh_once(self):
        config = read_config(self.config)
        now = time.time()
        stocks = pick_symbols(config, "stocks", ["SPY", "QQQ", "NVDA", "AAPL", "TSLA", "MSFT", "META", "GOOGL"])
        fetchers = {
            "ai": (60, ai_cards),
            "markets": (60, lambda: polymarket_cards(pick_tags(config))),
            "stocks": (120, lambda: stock_cards(stocks)),
            "crypto": (90, lambda: crypto_cards(pick_symbols(config, "crypto", ["BTC", "ETH", "SOL"]))),
            "news": (300, headlines),
            "marketnews": (300, lambda: market_news(stocks)),
            "ainews": (600, ai_news),
            "tech": (600, tech_news),
            "sports": (600, sports_news),
            "local": (600, local_news),
            "hn": (600, hacker_news),
            "scores": (60, lambda: scores(pick_leagues(config))),
            "status": (300, service_status),
            "fng": (1800, fear_greed),
        }
        wallet = str(env("POLYMARKET_WALLET") or config.get("polymarketWallet") or "")
        us_key = polymarket_us.load_session(polymarket_us.session_path(self.config))
        if us_key:
            # A Polymarket US key (scripts/polymarket_us.py) wins over a polymarket.com wallet.
            fetchers["positions"] = (60, lambda: polymarket_us.position_cards(us_key))
        elif WALLET.fullmatch(wallet):
            fetchers["positions"] = (60, lambda: polymarket_positions(wallet))
        if self.push_only or now - self.pushed_at < 300:
            fetchers.pop("ai")  # a collector is pushing fresher numbers than this machine has
        with self.lock:
            self.data["walletConnected"] = "positions" in fetchers
            if "positions" not in fetchers:
                self.data.pop("positions", None)
        # Feeds nobody is looking at are left alone: when nothing has polled in two
        # minutes, only the cheap ones keep refreshing.
        if now - self.last_viewed >= 120:
            for key in ("markets", "positions", "hn", "scores"):
                seconds = fetchers.pop(key, (600, None))[0]
                # Paused feeds age out like any other, so the TV's first poll after
                # hours away never shows old odds or P&L as if they were live.
                with self.lock:
                    if key in self.data and now - self.data[key]["fetchedAt"] > seconds * 3:
                        del self.data[key]
        for key, (seconds, fetch) in fetchers.items():
            # A request that never ends gets a second chance after five minutes.
            if now - self.attempted.get(key, 0) >= (max(seconds, 300) if key in self.running else seconds):
                self.attempted[key] = now
                self.running.add(key)
                threading.Thread(target=self.update, args=(key, seconds, fetch), daemon=True).start()

    def update(self, key, seconds, fetch):
        """Fetch one feed. Each has its own thread, so a slow or stuck site never holds up the others."""
        try:
            cards = fetch()
        except Exception as exc:
            code = getattr(exc, "code", None)
            print(f"{key}: {type(exc).__name__}{f' {code}' if code else ''}", flush=True)
            cards = []
        now = time.time()
        with self.lock:
            self.running.discard(key)
            if cards:
                self.data[key] = {"cards": cards, "fetchedAt": int(now)}
                return
            self.attempted[key] = now - max(0, seconds - 60)   # nothing came back: try again in a minute
            if key == "ai" and self.pushed_at:
                pass  # keep the last push while the coding PC sleeps; the TV hides it once stale
            elif key in self.data and now - self.data[key]["fetchedAt"] > seconds * 3:
                del self.data[key]


MEDIA_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,60}\.(m3u8|ts|jpg)")


def videos():
    """Names of the skyline loops this relay can stream (clear-day-home, snow-night-dash...)."""
    try:
        return sorted(path.stem for path in VIDEO_DIR.glob("*.m3u8"))
    except OSError:
        return []


def trusted(address, *also):
    """The TV, this PC, or a device on your Tailscale network."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return address in also or ip.is_loopback or ip in TAILSCALE


# What a Roku reports while it is off, or on with the screen dark.
ASLEEP = ("PowerOff", "Ready", "Headless", "DisplayOff", "Standby")


def roku_screen(screen):
    """"home" on Roku's home, "wait" while something sits on top of it, "roku" on Roku's other screens, else the app's id."""
    app = screen.find("app")
    # The display can report PowerOn while the wake screen is still visible.
    if app is None or (app.get("id") == "native-ui" and app.get("ui-location") == "27536"):
        return "wait"
    if app.get("id") is None:
        # "<app>Roku</app>": on an onn. Roku TV, for most of a second after Home is pressed in an app, before
        # Roku Home draws. Opening an app from the launcher went straight from one app to the other.
        return "home" if (app.text or "").strip() == "Roku" else "wait"
    if not (app.get("type") == "home" or app.get("id") in ("Roku", "native-ui")):
        return app.get("id") or "?"
    if app.get("ui-location", "home") != "home":
        return "roku"
    # Opening the launcher would cut off the screensaver. (Roku lists a voice-adapter for a second or
    # two every time Home appears, so that one is no reason to wait.)
    if screen.find("screensaver") is not None:
        return "wait"
    return "home"


class HomeWatch:
    """Decides when to open the launcher. Roku keeps the Home button to itself, so the relay can only follow it.

    With always set, every arrival on Roku's home opens the launcher. Only PRESSES of Home in a row, each
    within QUICK seconds of the launcher appearing, leave Roku's home up until something else is opened.
    Fewer would be too easy to do by accident.
    Without it, only a TV that has just woken up to Roku's home gets the launcher.
    """
    WAKE_WINDOW, STARTING, QUICK, SILENCE = 25, 4, 4, 30
    TRIES, PRESSES = 3, 4

    def __init__(self, always, now):
        self.always = always
        self.woke = False         # standby, or a long silence, has been seen
        self.wake_until = None
        self.last_seen = now
        self.opened_at = None     # when the relay asked for the launcher
        self.shown_at = None      # when it then appeared
        self.tries = 0            # requests since it last appeared
        self.presses = 1          # of Home, in quick succession
        self.stay = False         # the person chose Roku's home

    def opened(self, now):
        self.opened_at, self.shown_at = now, None
        self.tries += 1

    def refused(self, now):
        """The TV turned the request down, as it can while it puts an app away. Ask again in half a second."""
        self.opened_at = now - self.STARTING + 0.5

    def step(self, mode, screen, now):
        """mode is None when the TV didn't answer, screen when it wasn't asked or didn't answer. True: open the launcher."""
        if mode is None:
            # Deep sleep can turn off networking. Ignore brief Wi-Fi glitches.
            if now - self.last_seen >= self.SILENCE:
                self.woke = True
            return False
        self.last_seen = now
        if mode in ASLEEP:
            self.woke, self.wake_until, self.stay, self.opened_at, self.shown_at, self.tries = True, None, False, None, None, 0
            self.presses = 1
            return False
        if mode != "PowerOn":
            return False
        if self.woke:
            self.woke, self.wake_until = False, now + self.WAKE_WINDOW
        if screen is None:
            return False
        where = roku_screen(screen)
        if where == "wait":
            return False
        if where != "home":
            self.wake_until = None
            if where != "roku":
                self.tries = 0
            if where == "dev" and self.opened_at is not None and self.shown_at is None:
                self.shown_at = now
            elif where not in ("roku", "dev"):
                self.opened_at = self.shown_at = None
                self.presses = 1
            if where != "roku":
                self.stay = False
            return False
        if self.stay:
            return False
        if self.opened_at is not None:
            if self.shown_at is None:
                if now - self.opened_at < self.STARTING:
                    return False
                if self.tries < self.TRIES:
                    return True
                print("The launcher didn't open; leaving Roku's home until another app opens", flush=True)
                self.stay, self.opened_at = True, None
                return False
            else:
                self.presses = self.presses + 1 if now - self.shown_at < self.QUICK else 1
                if self.presses >= self.PRESSES:
                    self.stay, self.opened_at, self.shown_at, self.presses = True, None, None, 1
                    return False
        if not self.always and (self.wake_until is None or now >= self.wake_until):
            return False
        self.wake_until = None
        return True


def watch_home(tv, always, sleep=time.sleep, clock=time.monotonic):
    """Open our installed channel on Roku's home: every time with always, otherwise once per wake."""
    base = f"http://{tv}:8060/"
    def query(path):
        with urlopen(base + "query/" + path, timeout=2) as response:
            return ElementTree.fromstring(response.read(65536))

    # This TV often drops a request, sometimes halfway through its answer.
    failed = (OSError, ValueError, HTTPException, ElementTree.ParseError)
    def ask(path):
        try:
            return query(path)
        except failed:
            return None

    def power():
        info = ask("device-info")
        return None if info is None else info.findtext("power-mode")

    watch = HomeWatch(always, clock())
    pause = 1
    while True:
        if not always:
            sleep(2)
            mode = power()
            screen = ask("active-app") if mode == "PowerOn" else None
        else:
            # Roku's home stays on screen until the launcher replaces it, so look often. The TV answers in
            # about 30 ms. Ask about power only when it matters: a TV that's off still reports Roku's home.
            sleep(pause)
            screen = ask("active-app")
            if screen is None or roku_screen(screen) != "home":
                mode = None if screen is None else "PowerOn"
            else:
                mode = power()
                # A second look, so a home screen passed on the way into an app doesn't count.
                screen = ask("active-app") if mode == "PowerOn" else screen
            # Off but answering: still look often, because Roku's home is what it turns on to.
            pause = 0.1 if mode == "PowerOn" else 1 if mode is None else 0.25
        if not watch.step(mode, screen, clock()):
            continue
        watch.opened(clock())
        try:
            with urlopen(base + "launch/dev", data=b"", timeout=3):
                print("Opened launcher on Roku Home" if always else "Opened launcher after wake", flush=True)
        except failed as exc:
            if isinstance(exc, HTTPError):
                watch.refused(clock())
            print(f"Couldn't open the launcher: {type(exc).__name__}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    config = read_config(args.config)
    # Environment (.env) first; the old keys in the JSON config still work.
    # LIVE_PANEL_HOST is the address the TV calls. LIVE_PANEL_BIND=0.0.0.0 also answers on this
    # PC's other networks (Tailscale), so the relay survives its home address changing.
    host = str(ipaddress.IPv4Address(env("LIVE_PANEL_HOST", config.get("host"))))
    bind = str(ipaddress.IPv4Address(env("LIVE_PANEL_BIND", host)))
    tv = str(ipaddress.IPv4Address(env("ROKU_IP", config.get("roku"))))
    port = int(env("LIVE_PANEL_PORT", config.get("port", 8769)))
    token = env("LIVE_PANEL_TOKEN", config.get("token"))
    if not isinstance(token, str) or not re.fullmatch("[a-f0-9]{48}", token):
        raise ValueError("Use a random 48-character hex token")
    feeds = Feeds(args.config)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def setup(self):
            super().setup()
            self.connection.settimeout(130)   # longer than the TV keeps an idle connection

        def log_message(self, *_args):
            pass

        def reply(self, body, kind, cache="no-store"):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", cache)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def refuse(self, code=404):
            self.close_connection = True
            self.send_error(code)

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            path, _, query = self.path.partition("?")
            if not trusted(self.client_address[0], tv, host):
                return self.refuse()
            if secrets.compare_digest(path.encode(), f"/panel/{token}".encode()):
                # A web dashboard on this same computer can ask to count as a viewer too (docs/live-panel.md).
                local = query == "viewer=dashboard" and ipaddress.ip_address(self.client_address[0]).is_loopback
                if local or self.client_address[0] == tv:
                    feeds.mark_viewed()
                return self.reply(json.dumps(feeds.result(), ensure_ascii=True).encode(), "application/json")
            prefix = f"/m/{token}/"
            if not secrets.compare_digest(path[:len(prefix)].encode(), prefix.encode()):
                return self.refuse()
            name = path[len(prefix):]
            if name.endswith(".mp3"):
                for playlist in tuple(dashboard_music.PLAYLISTS.values()):
                    if name in playlist.tracks:
                        dashboard_music.LAST_MP3[0] = name
                        try:
                            return self.media_bytes(playlist.tracks[name].read_bytes(), "audio/mpeg")
                        except OSError:
                            return self.refuse()
                return self.refuse()
            if MEDIA_NAME.fullmatch(name):
                return self.video(name, query)
            if re.fullmatch(r"ring-\d{1,3}\.png", name):
                panel_art.ring(int(name[5:-4]))
            data = THUMBS.read(name)
            return self.reply(data, "image/png", "max-age=86400") if data else self.refuse()

        def video(self, name, query):
            """A playlist, a first picture, or one segment (all of it, or the byte range asked for)."""
            screen = self.client_address[0]
            turn = re.fullmatch(r"pass=(\d{1,5})", query)
            turn = int(turn[1]) if turn else 0
            try:
                if name.startswith("mix-") and name.endswith("-dash.m3u8"):
                    scene = name[4:-5]
                    queue = dashboard_music.tune_in(screen) if scene in videos() else None
                    if queue is None:
                        return self.refuse()
                    return self.reply(dashboard_music.master(scene, queue), "application/vnd.apple.mpegurl")
                if name.startswith("queue-"):
                    songs = dashboard_music.listing(name)
                    return self.reply(songs.encode(), "application/vnd.apple.mpegurl") if songs else self.refuse()
                audio = dashboard_music.audio_for(name)
                data = ((audio.parent if audio else VIDEO_DIR) / name).read_bytes()
                if name.endswith(".m3u8"):
                    if name.endswith("-home.m3u8"):
                        dashboard_music.tune_out(screen)
                    return self.reply(sky_loop.endless(data.decode()).encode(), "application/vnd.apple.mpegurl")
                if name.endswith(".jpg"):
                    return self.reply(data, "image/jpeg", "max-age=86400")
                if audio:
                    dashboard_music.heard(screen)
                    place = re.fullmatch(r"by=(\d{1,10})&cc=([0-9a-f]{1,16})", query)
                    if place:
                        data = sky_loop.placed(data, int(place[1]), place[2], audio, sky_loop.AAC_TICKS)
                    else:   # a stream that began before the relay was updated
                        data = sky_loop.moved(data, turn, audio, sky_loop.AAC_TICKS)
                else:
                    data = sky_loop.moved(data, turn, VIDEO_DIR / (name.rsplit("-", 1)[0] + ".m3u8"))
            except (OSError, IndexError):
                return self.refuse()
            self.media_bytes(data, "video/mp2t")

        def media_bytes(self, data, kind):
            size = len(data)
            first, last = 0, size - 1
            wanted = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
            if wanted and (wanted.group(1) or wanted.group(2)):
                if wanted.group(1):
                    first = int(wanted.group(1))
                    last = min(int(wanted.group(2) or last), last)
                else:
                    first = max(0, size - int(wanted.group(2)))
                if first > last:
                    return self.refuse(416)
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
            else:
                self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "max-age=86400")
            self.send_header("Content-Length", str(last - first + 1))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(memoryview(data)[first:last + 1])

        def do_POST(self):
            # Only the AI usage collector posts here, from this PC or over Tailscale, with the same token as the TV.
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if (self.path != "/usage" or not trusted(self.client_address[0], host) or not 0 < length <= 262_144
                    or not secrets.compare_digest((self.headers.get("X-Token") or "").encode(), token.encode())):
                return self.refuse()
            try:
                cards = json.loads(self.rfile.read(length)).get("cards")
            except (ValueError, AttributeError):
                cards = None
            if not (isinstance(cards, list) and 0 < len(cards) <= 20 and all(
                    isinstance(item, dict) and all(isinstance(value, (str, int, float)) for value in item.values())
                    for item in cards)):
                return self.refuse(400)
            feeds.push_usage([{key: short_text(value, 184) if isinstance(value, str) else value
                               for key, value in item.items()} for item in cards])
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()

    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, request, client_address):
            pass   # the TV drops video connections whenever it changes scene

    # Windows may start the relay before Ethernet has an address at sign-in.
    for attempt in range(16):
        try:
            server = Server((bind, port), Handler)
            break
        except OSError as exc:
            if attempt == 15 or getattr(exc, "winerror", None) != 10049:
                raise
            time.sleep(4)
    with server:
        threading.Thread(target=dashboard_music.load, daemon=True).start()
        always = env("ROKU_LAUNCH_ON_HOME") == "1"
        if always or env("ROKU_LAUNCH_ON_WAKE") == "1":
            threading.Thread(target=watch_home, args=(tv, always), daemon=True).start()
        threading.Thread(target=feeds.refresh, daemon=True).start()
        print("Roku live panel is ready", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()

