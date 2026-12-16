import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import dashboard_music
from home_config import home


class Preferences(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "source").mkdir()
        shutil.copy(ROOT / "source/home.json", self.root / "source")
        self.default = json.loads((self.root / "source/home.json").read_text())

    def configure(self, **cfg):
        (self.root / "config.local.json").write_text(json.dumps(cfg))
        return home(self.root)

    def test_default(self):
        self.assertEqual(home(self.root), self.default)
        self.assertEqual(self.configure(), self.default)

    def test_order_and_hiding(self):
        result = self.configure(favorites=["837", "12", "837", "13"], hidden=["13"])
        rest = [a for a in self.default["apps"] if a[1] not in ("837", "12", "13")]
        self.assertEqual(result["apps"], [["YouTube", "837"], ["Netflix", "12"]] + rest)

    def test_custom(self):
        place = dict(city="London", latitude=51.5, longitude=-0.1, timezone="Europe/London")
        result = self.configure(apps=[["Example", "1234"]], location=place, teams=["ABC"])
        self.assertEqual(result, dict(apps=[["Example", "1234"]], location=place))

    def test_invalid(self):
        for cfg in [dict(apps=[]), dict(favorites=["unknown"]), dict(location={}),
                    dict(apps=[["A", "1"], ["B", "1"]]), dict(apps=[["A", "1"]], hidden=["1"])]:
            with self.assertRaises(ValueError):
                self.configure(**cfg)

    def test_music(self):
        with patch.object(dashboard_music, "ROOT", self.root), patch.object(dashboard_music, "READY", {}):
            dashboard_music.load()
            self.assertFalse(dashboard_music.READY)
            tracks = ["https://example.com/1.mp3", {"spotify": "reference", "audio": "https://example.com/2.mp3"}]
            (self.root / "music.local.json").write_text(json.dumps(dict(tracks=tracks)))
            with patch.object(dashboard_music, "prepare", side_effect=lambda url: Path(url)):
                dashboard_music.load()
            self.assertEqual(list(dashboard_music.READY), ["1.mp3", "2.mp3"])
            with self.assertRaises(ValueError):
                dashboard_music.prepare("https://open.spotify.com/track/example")
