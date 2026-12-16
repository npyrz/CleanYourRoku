"""Read the repo's git-ignored .env into the environment.

Every secret the PC scripts use (the relay token, the Polymarket US key, local
IP addresses) comes from an environment variable. Put them in
a .env file at the top of the repo (copy .env.example), or set real environment
variables: a real variable always wins over the file. .gitignore keeps .env out
of git, so a fork never carries them.
"""
from __future__ import annotations

from home_config import settings
from functools import lru_cache
import os
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"
_LINE = re.compile(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")


def load_env(path: Path = ENV_FILE) -> None:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = _LINE.fullmatch(line)
        if not match:
            continue
        key, value = match.groups()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key, value)


def set_values(values: dict, path: Path = ENV_FILE) -> None:
    """Write or replace KEY=value lines in .env, keeping everything else as it is."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        lines = []
    pending = dict(values)
    for i, line in enumerate(lines):
        match = _LINE.fullmatch(line)
        if match and match.group(1) in pending:
            lines[i] = f"{match.group(1)}={pending.pop(match.group(1))}"
    lines += [f"{key}={value}" for key, value in pending.items()]
    temp = path.with_name(".env.tmp")
    temp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temp.replace(path)
    for key, value in values.items():
        os.environ[key] = str(value)


def env(name: str, default=None):
    value = os.environ.get(name, "").strip()
    return value or default


@lru_cache(maxsize=1)
def zone():
    """Time zone for every time on the dashboard, whatever the relay PC's own clock is set to."""
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(env("PANEL_TIMEZONE", settings().get("location", {}).get("timezone", "America/Chicago")))
    except Exception:  # Windows needs the tzdata package; without it, use this PC's zone
        return None
