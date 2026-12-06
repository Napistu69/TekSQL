"""Settings, themes, scaling, the update check and the single version number. No display needed."""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from oracle_viewer import APP_VERSION, URL_GITHUB, URL_OVERSEER, config, scaling, theme, updates  # noqa: E402
from oracle_viewer.settings import FONT_SIZE_MAX, FONT_SIZE_MIN, Settings  # noqa: E402


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="ov-settings-")
        self.cfg = os.path.join(self.dir, "config.json")
        self.env = mock.patch.dict(os.environ, {"TEKTRIBE_ORACLE_VIEWER_CONFIG": self.cfg})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_defaults_are_offline_and_remember_the_database(self):
        s = Settings()
        self.assertFalse(s.check_updates_on_startup)
        self.assertTrue(s.open_last_on_start)
        self.assertEqual(s.theme, "emerald")
        self.assertEqual(s.ui_scale, 0)

    def test_roundtrip(self):
        s = Settings()
        s.database_path, s.theme, s.font_size, s.ui_scale, s.page_size = "C:\\x\\chroma.sqlite3", "light", 14, 150, 100
        s.custom_accent = "#112233"
        s.save()
        t = Settings.load()
        self.assertEqual(t.to_dict(), s.to_dict())

    def test_tolerant_loader(self):
        t = Settings.from_dict({"font_size": 999, "ui_scale": 5000, "theme": "nope", "page_size": 7,
                                "check_updates_on_startup": "yes", "custom_text": "zzz", "window_geometry": "garbage",
                                "database_path": 12})
        self.assertEqual(t.font_size, FONT_SIZE_MAX)
        self.assertEqual(t.ui_scale, 200)
        self.assertEqual(t.theme, "emerald")
        self.assertEqual(t.page_size, 50)
        self.assertFalse(t.check_updates_on_startup)
        self.assertEqual((t.custom_text, t.window_geometry, t.database_path), ("", "", ""))
        self.assertEqual(Settings.from_dict({"font_size": 1}).font_size, FONT_SIZE_MIN)
        self.assertEqual(Settings.from_dict(None).to_dict(), Settings().to_dict())

    def test_broken_config_file_is_ignored(self):
        with open(self.cfg, "w") as fh:
            fh.write("{not json")
        self.assertEqual(Settings.load().to_dict(), Settings().to_dict())

    def test_config_never_lives_beside_the_app(self):
        with mock.patch.dict(os.environ, {"APPDATA": "C:\\Users\\x\\AppData\\Roaming"}):
            os.environ.pop("TEKTRIBE_ORACLE_VIEWER_CONFIG")
            p = config.config_path()
        self.assertTrue(p.endswith(os.path.join("TekTribe", "OracleViewer", "config.json")), p)
        self.assertFalse(p.startswith(config.app_dir()))

    def test_scale_labels(self):
        self.assertEqual(Settings.parse_scale("Auto"), 0)
        self.assertEqual(Settings.parse_scale("150%"), 150)
        self.assertEqual(Settings.parse_scale("900%"), 200)
        self.assertEqual(Settings.scale_choices()[0], "Auto")


class ThemeTests(unittest.TestCase):
    def test_every_preset_is_readable(self):
        for key in theme.PRESETS:
            self.assertEqual(theme.contrast_issues(theme.build_palette(key)), [], key)

    def test_custom_colours_apply(self):
        p = theme.build_palette("emerald", {"accent": "#AA5500", "bg": "#FFFFFF"})
        self.assertFalse(p["dark"])
        self.assertEqual(p["TEAL"], "#AA5500")


class ScalingTests(unittest.TestCase):
    def tearDown(self):
        scaling.set_factor(1.0)

    def test_px_follows_factor(self):
        scaling.set_factor(2.0)
        self.assertEqual(scaling.px(10), 20)
        self.assertEqual(scaling.px(0.2), 1)             # never collapses to nothing
        scaling.set_factor(99)
        self.assertEqual(scaling.factor(), 2.0)          # capped at 200%


class UpdateTests(unittest.TestCase):
    def test_versions(self):
        self.assertTrue(updates.is_newer("v0.2.0", "0.1.0"))
        self.assertFalse(updates.is_newer("v0.1.0", "0.1.0"))
        self.assertFalse(updates.is_newer("garbage", "0.1.0"))

    def _fake(self, payload=None, error=None):
        class Resp:
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def read(s, n=-1): return json.dumps(payload).encode()
        def opener(req, timeout=0):
            if error:
                raise error
            return Resp()
        return mock.patch("urllib.request.urlopen", opener)

    def test_newer_latest_and_errors(self):
        with self._fake({"tag_name": "v9.0.0", "html_url": URL_GITHUB + "/releases/tag/v9.0.0"}):
            r = updates.check_latest()
        self.assertTrue(r.update_available)
        with self._fake({"tag_name": "v9.0.0", "html_url": "https://evil.example/x"}):
            self.assertTrue(updates.check_latest().url.startswith(URL_GITHUB))     # only our own repo pages
        with self._fake({"tag_name": "v" + APP_VERSION}):
            self.assertEqual(updates.check_latest().status, updates.LATEST)
        with self._fake(error=urllib.error.URLError("offline")):
            self.assertEqual(updates.check_latest().status, updates.ERROR)
        err = urllib.error.HTTPError("u", 404, "nf", {}, None)
        with self._fake(error=err):
            self.assertEqual(updates.check_latest().status, updates.NO_RELEASES)


class HonestyTests(unittest.TestCase):
    """The promises in the README, enforced."""

    def source(self, name):
        with open(os.path.join(ROOT, "oracle_viewer", name), encoding="utf-8") as fh:
            return fh.read()

    def test_only_updates_py_touches_the_network(self):
        net = re.compile(r"\b(urllib|socket|http\.client|requests|httpx|ftplib|smtplib|telnetlib)\b")
        for name in sorted(os.listdir(os.path.join(ROOT, "oracle_viewer"))):
            if name.endswith(".py") and name != "updates.py":
                code = "\n".join(l for l in self.source(name).splitlines() if not l.strip().startswith(("#", '"""')))
                self.assertIsNone(net.search(code), name)

    def test_webbrowser_only_opens_fixed_project_links(self):
        self.assertTrue(URL_GITHUB.startswith("https://github.com/Napistu69/"))
        self.assertEqual(URL_OVERSEER, "https://overseer.ae")

    def test_version_is_in_one_place_and_everywhere(self):
        self.assertRegex(APP_VERSION, r"^\d+\.\d+\.\d+$")
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import version_info
        self.assertIn(f"FileVersion', '{APP_VERSION}'", version_info.render())
        with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as fh:
            self.assertRegex(fh.read(), rf"## \[{re.escape(APP_VERSION)}\]")
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
            self.assertIn(APP_VERSION, fh.read())

    def test_windows_build_copies_the_docs_the_tests_need(self):
        """build_windows.ps1 copies a work tree; LICENSE, CHANGELOG and README must go with it."""
        with open(os.path.join(ROOT, "build_windows.ps1"), encoding="utf-8") as fh:
            script = fh.read()
        for name in ("LICENSE", "CHANGELOG.md", "README.md", "build_windows.ps1", "app.py", "oracle_viewer", "assets", "tests", "tools"):
            self.assertIn('"' + name + '"', script, name)

    def test_licence_is_mit_with_tektribe_copyright(self):
        with open(os.path.join(ROOT, "LICENSE"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertTrue(text.startswith("MIT License"))
        self.assertIn("Copyright (c) 2026 TekTribe / Napištu", text)

    def test_icons_exist_and_are_real(self):
        for rel in ("assets/icon.svg", "assets/icon.png", "assets/icon.ico", "assets/png/icon-512.png"):
            self.assertGreater(os.path.getsize(os.path.join(ROOT, rel)), 500, rel)
        with open(os.path.join(ROOT, "assets", "icon.ico"), "rb") as fh:
            head = fh.read(6)
        self.assertEqual(head[:4], b"\x00\x00\x01\x00")
        self.assertGreaterEqual(int.from_bytes(head[4:6], "little"), 6)      # several sizes packed in


class RecentAndFeatureSettingsTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="ov-settings2-")
        self.cfg = os.path.join(self.dir, "config.json")
        self.env = mock.patch.dict(os.environ, {"TEKTRIBE_ORACLE_VIEWER_CONFIG": self.cfg})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_remember_database_keeps_five_newest_first_and_persists(self):
        s = Settings()
        for i in range(7):
            s.remember_database(os.path.join(self.dir, f"db{i}.sqlite3"))
        self.assertEqual(len(s.recent_databases), 5)
        self.assertTrue(s.recent_databases[0].endswith("db6.sqlite3"))
        self.assertTrue(s.recent_databases[-1].endswith("db2.sqlite3"))
        s.remember_database(os.path.join(self.dir, "db3.sqlite3"))  # move existing to front
        self.assertTrue(s.recent_databases[0].endswith("db3.sqlite3"))
        self.assertEqual(len(s.recent_databases), 5)
        self.assertEqual(s.recent_databases.count(s.recent_databases[0]), 1)
        s.save()
        loaded = Settings.load()
        self.assertEqual(loaded.recent_databases, s.recent_databases)
        self.assertTrue(loaded.database_path.endswith("db3.sqlite3"))

    def test_old_overseer_folder_migrates_to_last_folder(self):
        raw = {"overseer_folder": "C:\\old\\Overseer", "database_path": "C:\\old\\chroma.sqlite3"}
        s = Settings.from_dict(raw)
        self.assertEqual(s.last_folder, "C:\\old\\Overseer")
        self.assertEqual(s.database_path, "C:\\old\\chroma.sqlite3")

    def test_monospace_and_live_search_defaults_and_roundtrip(self):
        s = Settings()
        self.assertFalse(s.monospace_body)
        self.assertTrue(s.live_search)
        s.monospace_body = True
        s.live_search = False
        s.save()
        loaded = Settings.load()
        self.assertTrue(loaded.monospace_body)
        self.assertFalse(loaded.live_search)


if __name__ == "__main__":
    unittest.main()
