#!/usr/bin/env python3
"""Show your Polymarket US positions on the dashboard (polymarket.us, the US exchange).

    python3 scripts/polymarket_us.py
    python3 scripts/polymarket_us.py --disconnect

Polymarket US has no public profile lookup: your positions are only readable
with your own API key, made at https://polymarket.us/developer. This asks for
the Key ID and Secret Key in the terminal (the secret is not echoed), or reads
POLYMARKET_KEY_ID and POLYMARKET_SECRET_KEY from the environment, checks
them against Polymarket, and saves them to the repo's .env file, which git
ignores, so they never reach a commit or a fork.

A Polymarket US key can also place trades: the docs offer no read-only key. The
relay only ever sends GET requests for positions and balances, but anyone who
can read .env could use the key. Keep it on your own PC, and revoke it
at polymarket.us/developer if the PC is shared or the file leaks.

Needs the cryptography package (pip3 install cryptography).
"""
from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import getpass
import json
import math
import os
from pathlib import Path
import sys
import time
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_env import ROOT, load_env, set_values  # noqa: E402

load_env()

API = "https://api.polymarket.us"
GATEWAY = "https://gateway.polymarket.us"  # public market data, no key
MAX_BODY = 2_000_000
TAKER_FEE = 0.0695  # the standard rate at docs.polymarket.us/fees; the API does not say which rate an account pays


def session_path(config: Path) -> Path:
    return config.with_name("live-panel.polymarket-us.json")


def load_session(path: Path | None = None) -> dict | None:
    """The key from the environment (.env); an older JSON file at path still works."""
    key_id, secret = os.environ.get("POLYMARKET_KEY_ID", "").strip(), os.environ.get("POLYMARKET_SECRET_KEY", "").strip()
    if key_id and secret:
        return {"keyId": key_id, "secretKey": secret}
    if path is None:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (FileNotFoundError, ValueError):
        return None
    if isinstance(data, dict) and data.get("keyId") and data.get("secretKey"):
        return data
    return None


def _signer(secret: str):
    from cryptography.hazmat.primitives.asymmetric import ed25519
    raw = base64.b64decode(secret.strip(), validate=True)
    if len(raw) < 32:
        raise ValueError("That Secret Key is too short")
    return ed25519.Ed25519PrivateKey.from_private_bytes(raw[:32])


class _NoRedirect(HTTPRedirectHandler):
    """A signed request goes to Polymarket or nowhere: a redirect would carry the key ID and signature along."""

    def redirect_request(self, *_args):
        return None


def signed_get(session: dict, path: str):
    """GET an authenticated endpoint. Signs timestamp + method + path, as the docs describe."""
    key = _signer(session["secretKey"])
    stamp = str(int(time.time() * 1000))
    signature = base64.b64encode(key.sign(f"{stamp}GET{path}".encode())).decode()
    request = Request(API + path, headers={
        "X-PM-Access-Key": session["keyId"],
        "X-PM-Timestamp": stamp,
        "X-PM-Signature": signature,
        "Accept": "application/json",
        "User-Agent": "CleanYourRoku/1.2",
    })
    with build_opener(_NoRedirect()).open(request, timeout=10) as reply:
        body = reply.read(MAX_BODY + 1)
    if len(body) > MAX_BODY:
        raise ValueError("Reply too large")
    return json.loads(body)


def public_get(path: str):
    request = Request(GATEWAY + path, headers={"Accept": "application/json", "User-Agent": "CleanYourRoku/1.2"})
    with urlopen(request, timeout=8) as reply:
        return json.loads(reply.read(MAX_BODY))


_NAMES: dict[str, str] = {}


def market_name(slug: str) -> str:
    """The pick a market is about ("Bears" in "Pro Football Champion 2027"). Public, cached."""
    if slug not in _NAMES:
        try:
            data = public_get(f"/v1/market/slug/{quote(slug, safe='')}")
            market = data.get("market", data) if isinstance(data, dict) else {}
            _NAMES[slug] = str(market.get("title") or "").strip()
        except (OSError, ValueError):
            return ""  # try again next refresh
    return _NAMES[slug]


def _num(value, default=0.0):
    if isinstance(value, dict):
        value = value.get("value")
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _short(text, limit):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def cash_out(slug: str, size: float):
    """What closing a position now would pay after the fee, or None if there are not enough buyers.

    This is the value the app puts on each bet. Like a real sale it takes the best offers first,
    so a large position in a quiet market is worth less than its size times the last price.
    """
    try:
        book = public_get(f"/v1/markets/{quote(slug, safe='')}/book")["marketData"]
    except HTTPError as error:
        if error.code in (400, 404):   # no order book, as with a combo
            return None
        raise   # keep the last values rather than jump to a different kind for a minute
    levels = [(_num(level.get("px")), _num(level.get("qty"))) for level in book.get("bids" if size > 0 else "offers") or []]
    left, paid, fee = abs(size), 0.0, 0.0
    for price, quantity in sorted(levels, reverse=size > 0):
        sold = min(left, quantity)
        paid += sold * (price if size > 0 else 1 - price)
        fee += TAKER_FEE * sold * price * (1 - price)
        left -= sold
        if left < 0.01:
            return math.floor((paid - round(fee, 2)) * 100 + 1e-6) / 100
    return None


def position_cards(session: dict):
    """Dashboard cards: a summary, then one card per open position (largest first).

    As in the app, the total counts positions at their last price, and each bet shows its cash-out value.
    """
    reply = signed_get(session, "/v1/portfolio/positions")
    positions = reply.get("positions") if isinstance(reply, dict) else None
    if not isinstance(positions, dict):
        raise ValueError("Unexpected positions reply")
    try:
        balances = signed_get(session, "/v1/account/balances").get("balances") or []
        usd = next((b for b in balances if isinstance(b, dict) and b.get("currency", "USD") == "USD"), {})
        cash = _num(usd.get("currentBalance"))
    except (OSError, ValueError, AttributeError):
        cash = None
    held = []
    for slug, p in positions.items():
        if not isinstance(p, dict) or p.get("expired"):
            continue
        size = _num(p.get("netPositionDecimal"), _num(p.get("netPosition")))
        if abs(size) >= 0.01:
            # cashValue is the position at its last price, whatever the API reference calls it.
            held.append((_num(p.get("cashValue")), size, slug, p))
    held.sort(key=lambda row: row[0], reverse=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        sales = list(pool.map(lambda row: cash_out(row[2], row[1]), held[:12]))
    rows = []
    for (last, size, slug, p), sale in zip(held, sales):
        meta = p.get("marketMetadata") if isinstance(p.get("marketMetadata"), dict) else {}
        cost = _num(p.get("cost"))
        value = last if sale is None else sale
        pnl = value - cost
        shares = abs(size)
        avg = _num(p.get("costPerShare")) or cost / shares
        now = last / shares
        pct = pnl / cost * 100 if cost else 0.0
        outcome = meta.get("outcome") or ("No" if size < 0 else "Yes")
        pick = market_name(meta.get("slug") or slug)
        # "Yes" on "Bears" reads as BEARS; "No" on it as NO BEARS.
        side = _short(pick if pick and outcome == "Yes" else f"{outcome} {pick}".strip(), 20)
        title = meta.get("title") or slug
        rows.append((value, {
            "title": f"{side}: {title}",
            "detail": f"{shares:,.1f} sh @ {avg * 100:.0f}c -> {now * 100:.0f}c  ·  {pnl:+,.2f} USD ({pct:+.0f}%)",
            "sym": side, "event": _short(title, 90), "value": f"${value:,.2f}",
            "pnl": round(pnl, 2), "pct": round(pct),
            "line": f"{shares:,.1f} sh  {avg * 100:.0f}c -> {now * 100:.0f}c",
        }))
    rows.sort(key=lambda row: row[0], reverse=True)
    cards = [card for _, card in rows]
    pnl_total = sum(card["pnl"] for card in cards)
    total = sum(row[0] for row in held) + (cash or 0.0)
    detail = f"{len(held)} open positions  ·  unrealized {pnl_total:+,.2f} USD"
    if cash is not None:
        detail += f"  ·  cash ${cash:,.2f}"
    summary = {"title": f"Polymarket US portfolio ${total:,.2f}", "detail": detail,
               "kind": "summary", "value": f"${total:,.2f}", "pnl": round(pnl_total, 2)}
    return [summary] + cards


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, default=ROOT / "build" / "live-panel.local.json",
                        help="the relay's config (only used to remove an older saved-key file)")
    parser.add_argument("--disconnect", action="store_true", help="remove the key from .env")
    args = parser.parse_args()
    path = session_path(args.config)
    if args.disconnect:
        set_values({"POLYMARKET_KEY_ID": "", "POLYMARKET_SECRET_KEY": ""})
        path.unlink(missing_ok=True)
        print("Removed the saved Polymarket US key. Revoke it too at https://polymarket.us/developer.")
        return
    key_id = os.environ.get("POLYMARKET_KEY_ID", "").strip()
    secret = os.environ.get("POLYMARKET_SECRET_KEY", "").strip()
    if not (key_id and secret):
        print("Make a key at https://polymarket.us/developer (sign in the same way as in the app).")
        key_id = input("Key ID: ").strip()
        secret = getpass.getpass("Secret Key (hidden): ").strip()
    session = {"keyId": key_id, "secretKey": secret}
    try:
        _signer(secret)
        cards = position_cards(session)
    except HTTPError as error:
        raise SystemExit(f"Polymarket said {error.code}: check the Key ID and Secret Key, and the PC's clock.")
    except (ValueError, OSError) as error:
        raise SystemExit(f"Could not use that key: {error}")
    set_values({"POLYMARKET_KEY_ID": key_id, "POLYMARKET_SECRET_KEY": secret})
    path.unlink(missing_ok=True)  # an older copy outside .env
    print(f"Connected. {cards[0]['title']}  ({cards[0]['detail']})")
    print("The relay picks it up within a minute; open the Dashboard on the TV.")


if __name__ == "__main__":
    main()
