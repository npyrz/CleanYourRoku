"""AI token usage and cost, read straight from Claude Code's and Codex's own session logs.

T3 Code's usage cache only refreshes when T3 scans, so on its own it can be hours old. This module reads
~/.claude/projects and ~/.codex/sessions directly (only files changed in the last 31 days, and only
files that changed since the last read), prices each request with LiteLLM's public price list, the same
list T3 uses, and fills in any other provider (OpenCode, Antigravity...) from T3's cache. How much of your
Claude and Codex plans is left comes from T3 Code too.

It has no relay globals, so it can also run on its own on the PC you code on:
    python3 scripts/ai_usage.py            print today's numbers
    python3 scripts/ai_usage.py --push URL  send them to a relay on another machine every minute
"""
import json
import os
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from local_env import env, load_env, zone

HOME = Path.home()
CLAUDE_DIR = HOME / ".claude" / "projects"
CODEX_DIR = HOME / ".codex" / "sessions"
CODEX_ARCHIVE = HOME / ".codex" / "archived_sessions"  # threads you archive in Codex move here
T3_CACHE = HOME / ".t3" / "userdata" / "usage-summary-cache-v1.json"
T3_LIMITS = HOME / ".t3" / "caches"
PRICES_URL = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
PRICES_FILE = Path(__file__).resolve().parent.parent / "build" / "litellm-prices.json"
DAYS = 31
KINDS = ("uncached", "cached", "write5m", "write1h", "output")

PROVIDER_NAMES = {"claude": "Claude", "codex": "Codex", "opencode": "OpenCode", "antigravity": "Antigravity",
                  "gemini": "Gemini", "cursor": "Cursor"}

_files = {}   # path -> (mtime, size, records); records: list of (provider, id, day, model, tier, prompt size, tokens)
_limits = {}  # path -> (ISO time, Codex rate_limits) from that file's newest request
_prices = {"data": None, "at": 0.0}


def compact(n):
    for size, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= size:
            return f"{n / size:.1f}{suffix}".replace(".0", "")
    return str(int(n))


def stamp(timestamp):
    return datetime.fromtimestamp(timestamp).astimezone(zone()).strftime("%b %d, %I:%M %p")


def local_day(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(zone()).date().isoformat()


def claude_records(path):
    out = []
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if '"usage"' not in line or '"assistant"' not in line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            msg = row.get("message") or {}
            usage = msg.get("usage")
            if row.get("type") != "assistant" or not usage or not row.get("timestamp"):
                continue
            model = msg.get("model") or ""
            if not model or model.startswith("<"):
                continue
            key = (msg.get("id") or "") + ":" + (row.get("requestId") or "")
            day = local_day(row["timestamp"])
            out.append(("claude", key, day, model, "", *claude_tokens(usage)))
            # An advisor call runs on its own model inside the same request; the top-level usage leaves it out.
            for n, step in enumerate(usage.get("iterations") or []):
                if step.get("type") == "advisor_message" and step.get("model"):
                    out.append(("claude", f"{key}:advisor{n}", day, step["model"], "", *claude_tokens(step)))
    return out


def claude_tokens(usage):
    """(prompt size, (uncached, cache read, 5-minute cache write, 1-hour cache write, output))."""
    write = int(usage.get("cache_creation_input_tokens") or 0)
    hour = int((usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0)
    tokens = (int(usage.get("input_tokens") or 0), int(usage.get("cache_read_input_tokens") or 0),
              max(write - hour, 0), hour, int(usage.get("output_tokens") or 0))
    return sum(tokens[:4]), tokens


def read_lines(path):
    """Lines of a session log; Codex compresses older ones to .jsonl.zst."""
    if path.name.endswith(".zst"):
        if not zstd:
            return []
        with open(path, "rb") as handle:
            return zstd(handle.read()).decode("utf-8", "replace").splitlines()
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.readlines()


def _zstd():
    try:
        from compression import zstd as module  # Python 3.14+
        return module.decompress
    except ImportError:
        pass
    try:
        import zstandard
        return lambda data: zstandard.ZstdDecompressor().decompressobj().decompress(data)
    except ImportError:
        return None


zstd = _zstd()


def codex_records(path):
    out = []
    model, tier, previous = "", "", None
    for n, line in enumerate(read_lines(path)):
        if "thread_settings_applied" not in line and "turn_context" not in line and "token_count" not in line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        payload = row.get("payload") or {}
        kind = payload.get("type") if row.get("type") == "event_msg" else row.get("type")
        if kind == "thread_settings_applied":
            settings = payload.get("thread_settings") or {}
            model = settings.get("model") or model
            tier = settings.get("service_tier") or tier
        elif kind == "turn_context":
            model = payload.get("model") or model
        elif kind == "token_count":
            info = payload.get("info") or {}
            last, total = info.get("last_token_usage"), info.get("total_token_usage")
            if not last or not row.get("timestamp") or (total, last) == previous:
                continue  # Codex repeats the last count when nothing new was spent
            previous = (total, last)
            limits = payload.get("rate_limits") or {}
            if limits.get("primary") and (limits.get("limit_id") or "codex") == "codex":
                _limits[path] = (row["timestamp"], limits)
            prompt = int(last.get("input_tokens") or 0)
            cached = int(last.get("cached_input_tokens") or 0)
            write = int(last.get("cache_write_input_tokens") or 0)
            tokens = (max(prompt - cached - write, 0), cached, write, 0, int(last.get("output_tokens") or 0))
            if any(tokens):
                out.append(("codex", f"{path.name}:{n}", local_day(row["timestamp"]), model, tier, prompt, tokens))
    return out


def logs(root):
    """Every .jsonl under root. Skips folders it can't list, and reaches past Windows' 260-character limit."""
    base = str(root)
    if os.name == "nt" and not base.startswith("\\\\?\\"):
        base = "\\\\?\\" + os.path.abspath(base)
    for folder, _, names in os.walk(base):
        for name in names:
            if name.endswith(".jsonl") or name.endswith(".jsonl.zst"):
                yield Path(folder) / name


def scan():
    """Refresh the per-file record cache; only files touched since the last scan are reread."""
    cutoff = time.time() - DAYS * 86400
    seen = set()
    for root, reader in ((CLAUDE_DIR, claude_records), (CODEX_DIR, codex_records), (CODEX_ARCHIVE, codex_records)):
        if not root.is_dir():
            continue
        for path in logs(root):
            try:
                info = path.stat()
            except OSError:
                continue
            if info.st_mtime < cutoff:
                continue
            seen.add(path)
            old = _files.get(path)
            if old and old[0] == info.st_mtime and old[1] == info.st_size:
                continue
            try:
                _files[path] = (info.st_mtime, info.st_size, reader(path))
            except Exception:  # a file being written or a damaged archive: try again next scan
                continue
    for path in list(_files):
        if path not in seen:
            del _files[path]
            _limits.pop(path, None)


def iso_time(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def t3_limits():
    """{name: (when checked, [(window minutes, percent used, reset time)])} from T3 Code's provider cache.

    T3 Code asks Claude and Codex for your plan limits every few minutes. Claude Code doesn't keep
    its limits in its own logs, so this is where they come from."""
    found = {}
    for name, file in (("Claude", "claudeAgent.json"), ("Codex", "codex.json")):
        try:
            limits = json.loads((T3_LIMITS / file).read_text(encoding="utf-8"))["usageLimits"]
            checked = iso_time(limits["checkedAt"])
            windows = {}
            for window in limits["windows"]:     # extra windows can cover a single model; the first of each kind is the plan's
                if window.get("kind") in ("session", "weekly") and window.get("windowDurationMins"):
                    windows.setdefault(window["kind"], (int(window["windowDurationMins"]), float(window["usedPercent"]),
                                                        iso_time(window["resetsAt"]) if window.get("resetsAt") else None))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if windows and time.time() - checked < 86400:
            found[name] = (checked, [windows[kind] for kind in ("session", "weekly") if kind in windows])
    return found


def codex_log_limits():
    """The same, for Codex, as of the newest request in its logs."""
    if not _limits:
        return None
    seen_at, limits = max(_limits.values(), key=lambda item: item[0])
    windows = [limits.get(key) or {} for key in ("primary", "secondary")]
    return iso_time(seen_at), [(int(window["window_minutes"]), float(window.get("used_percent") or 0), window.get("resets_at"))
                               for window in windows if window.get("window_minutes")]


def limit_card(card, name, minutes, used, resets, checked=None):
    period = f"{minutes // 1440}d" if minutes % 1440 == 0 else (f"{minutes // 60}h" if minutes % 60 == 0 else f"{minutes}m")
    if resets and resets < time.time():
        used, resets = 0.0, None  # the window rolled over since then; the next reset is unknown
    remaining = round(max(0, min(100, 100 - used)))
    when = stamp(resets) if resets else ""
    return card(f"{remaining}% of {period} {name} allowance left",
                f"{name} subscription · {period} window" + (f" · resets {when}" if when else "")
                + (f" · as of {stamp(checked)}" if checked else ""),
                label=f"{name} {period}", pct=remaining, sub=f"resets {when}" if when else "", resets=when)


def limit_cards(card=None):
    """What is left of each plan's 5-hour and weekly allowance: Claude first, then Codex."""
    card = card or (lambda title, detail, **extra: dict(title=title, detail=detail, **extra))
    found = t3_limits()
    logged = codex_log_limits()
    if logged and logged[0] > found.get("Codex", (0,))[0]:
        found["Codex"] = logged
    return [limit_card(card, name, *window, checked) for name, (checked, windows) in found.items() for window in windows]


def prices():
    """LiteLLM's price list, refreshed once a day and kept on disk for when the network is down."""
    if _prices["data"] and time.time() - _prices["at"] < 86400:
        return _prices["data"]
    try:
        if PRICES_FILE.exists() and time.time() - PRICES_FILE.stat().st_mtime < 86400:
            data = json.loads(PRICES_FILE.read_text(encoding="utf-8"))
        else:
            with urllib.request.urlopen(PRICES_URL, timeout=20) as response:
                raw = response.read()
            data = json.loads(raw)
            PRICES_FILE.parent.mkdir(parents=True, exist_ok=True)
            PRICES_FILE.write_bytes(raw)
    except (OSError, ValueError):
        if _prices["data"]:
            return _prices["data"]
        data = json.loads(PRICES_FILE.read_text(encoding="utf-8")) if PRICES_FILE.exists() else {}
    _prices.update(data=data, at=time.time())
    return data


def price(table, model, tier, prompt, tokens):
    """Dollar cost of one request. Long prompts and the priority tier have their own rates in the list."""
    entry = table.get(model) or table.get("anthropic/" + model) or table.get("openai/" + model)
    if not entry:
        return None
    def rate(name):
        # Highest "above_<N>k_tokens" band the prompt passed, then the tier variant, then the plain rate.
        bands = sorted((int(key[len(name) + 7:-8]) for key in entry
                        if key.startswith(name + "_above_") and key.endswith("k_tokens")
                        and key[len(name) + 7:-8].isdigit()), reverse=True)
        names = [f"{name}_above_{n}k_tokens" for n in bands if prompt > n * 1000][:1] + [name]
        for base_name in names:
            for key in ([f"{base_name}_{tier}"] if tier in ("priority", "flex") else []) + [base_name]:
                if entry.get(key) is not None:
                    return float(entry[key])
        return 0.0
    base = rate("input_cost_per_token")
    read = rate("cache_read_input_token_cost") or base
    write = rate("cache_creation_input_token_cost") or base
    hour = rate("cache_creation_input_token_cost_above_1hr") or write
    uncached, cached, write5m, write1h, output = tokens
    return (uncached * base + cached * read + write5m * write + write1h * hour
            + output * rate("output_cost_per_token"))


def t3_other(skip):
    """Buckets for providers this module does not read itself, from T3's cache."""
    try:
        raw = json.loads(T3_CACHE.read_text(encoding="utf-8"))
        summary = max((item["summary"] for item in raw["entries"]), key=lambda item: item["readAt"])
    except (OSError, ValueError, KeyError):
        return []
    rows = []
    for item in summary.get("buckets") or []:
        if item.get("provider") in skip:
            continue
        totals = item.get("totals") or {}
        tokens = sum(int(totals.get(kind) or 0) for kind in
                     ("uncachedInputTokens", "cachedInputTokens", "cacheCreationTokens", "outputTokens"))
        rows.append((item.get("provider") or "other", item.get("day"), tokens, float(item.get("costUsd") or 0)))
    return rows


def buckets():
    """(provider, day, tokens, cost) rows for the last 31 days, one per request."""
    scan()
    table = prices()
    rows, seen = [], set()
    for _, _, records in _files.values():
        for provider, key, day, model, tier, prompt, tokens in records:
            if key in seen:
                continue
            seen.add(key)
            rows.append((provider, day, sum(tokens), price(table, model, tier, prompt, tokens) or 0.0))
    readers = {"claude": CLAUDE_DIR, "codex": CODEX_DIR}
    return rows + t3_other({name for name, root in readers.items() if root.is_dir()})


def usage_cards(today=None, card=None):
    """Dashboard cards: one per provider (today / 7 days / 7-day cost) and a total with the 30-day cost."""
    card = card or (lambda title, detail, **extra: dict(title=title, detail=detail, **extra))
    today = today or datetime.now(zone()).date()
    week = {today.fromordinal(today.toordinal() - i).isoformat() for i in range(7)}
    month = {today.fromordinal(today.toordinal() - i).isoformat() for i in range(30)}
    day = today.isoformat()
    per, cost30 = {}, 0.0
    for provider, bucket_day, tokens, cost in buckets():
        if bucket_day in month:
            cost30 += cost
        row = per.setdefault(provider, {"today": 0, "week": 0, "cost": 0.0})
        if bucket_day == day:
            row["today"] += tokens
        if bucket_day in week:
            row["week"] += tokens
            row["cost"] += cost
    if not any(row["week"] for row in per.values()):
        return []  # no logs on this machine: leave pushed numbers alone instead of showing zeros
    snap = stamp(time.time())
    cards = []
    for key, row in sorted(per.items(), key=lambda kv: -kv[1]["week"]):
        if not row["week"]:
            continue
        name = PROVIDER_NAMES.get(key, key.title())
        cards.append(card(f"{name}: {compact(row['today'])} tokens today  ·  {compact(row['week'])} this week",
                          f"${row['cost']:,.2f} over 7 days  ·  as of {snap}",
                          kind="provider", label=name, today=compact(row["today"]), week=compact(row["week"]),
                          cost=f"${row['cost']:,.2f}"))
    total_today = sum(r["today"] for r in per.values())
    total_week = sum(r["week"] for r in per.values())
    total_cost = sum(r["cost"] for r in per.values())
    cards.append(card(f"All AI: {compact(total_today)} tokens today  ·  {compact(total_week)} this week",
                      f"${total_cost:,.2f} this week  ·  ${cost30:,.2f} in 30 days  ·  as of {snap}",
                      kind="total", label="Total", today=compact(total_today), week=compact(total_week),
                      cost=f"${total_cost:,.2f}", cost30=f"${cost30:,.0f}", snap=snap))
    return cards


def push(url, token, every=60):
    """Send the cards to a relay on another machine, forever."""
    while True:
        try:
            usage = usage_cards()
            body = json.dumps({"cards": limit_cards() + usage, "sentAt": int(time.time())}).encode()
            request = urllib.request.Request(url.rstrip("/") + "/usage", data=body, method="POST",
                                             headers={"Content-Type": "application/json", "X-Token": token})
            urllib.request.urlopen(request, timeout=15).read()
        except Exception as error:  # keep pushing through relay restarts and network blips
            print(f"push failed: {type(error).__name__}: {error}", file=sys.stderr)
        time.sleep(every)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--push":
        load_env()
        push(sys.argv[2], env("LIVE_PANEL_TOKEN", ""))
    else:
        started = time.time()
        usage = usage_cards()
        for item in limit_cards() + usage:
            print(item["title"], "|", item["detail"])
        print(f"({time.time() - started:.1f}s, {len(_files)} files)")
