"""Private overrides for the stock launcher catalog and relay location."""
import json
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]


def settings(root=ROOT):
    path = root / "config.local.json"
    cfg = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    allowed = {"apps", "favorites", "hidden", "location", "teams", "localFeed"}
    if not isinstance(cfg, dict) or set(cfg) - allowed:
        raise ValueError("Unknown config.local.json fields. See config.example.json")
    if "location" in cfg:
        loc = cfg["location"]
        if not isinstance(loc, dict) or set(loc) != {"city", "latitude", "longitude", "timezone"}:
            raise ValueError("location needs city, latitude, longitude and timezone")
        if not isinstance(loc["city"], str) or not loc["city"].strip():
            raise ValueError("Provide a city name")
        for key, limit in (("latitude", 90), ("longitude", 180)):
            if type(loc[key]) not in (int, float) or not -limit <= loc[key] <= limit:
                raise ValueError(f"Invalid {key}")
        ZoneInfo(loc["timezone"])
    if "teams" in cfg and (not isinstance(cfg["teams"], list) or
                           not all(isinstance(t, str) for t in cfg["teams"])):
        raise ValueError("teams must be a list of ESPN abbreviations")
    if "localFeed" in cfg and not str(cfg["localFeed"]).startswith("https://"):
        raise ValueError("localFeed must be an HTTPS RSS URL")
    return cfg


def home(root=ROOT):
    cfg = settings(root)
    default = json.loads((root / "source/home.json").read_text(encoding="utf-8"))
    apps = cfg.get("apps", default["apps"])
    if not isinstance(apps, list):
        raise ValueError("apps must be an array")
    catalog = {}
    for row in apps:
        if (not isinstance(row, list) or len(row) != 2 or
                not all(isinstance(v, str) and v.strip() for v in row) or
                not (row[1].isdecimal() or row[1] == "mychannel") or row[1] in catalog):
            raise ValueError('Use unique ["Name", "numeric ID"] pairs in apps')
        catalog[row[1]] = row
    def ids(key):
        values = cfg.get(key, [])
        if not isinstance(values, list) or any(not isinstance(v, str) or v not in catalog for v in values):
            raise ValueError(f"{key} must list app IDs from the catalog as strings")
        return dict.fromkeys(values)
    hidden = ids("hidden")
    order = dict.fromkeys([*ids("favorites"), *catalog])
    visible = [catalog[key] for key in order if key not in hidden]
    if not visible:
        raise ValueError("Keep at least one visible app")
    return {"apps": visible, "location": cfg.get("location", default["location"])}
