"""Settings, the move from Oracle Viewer, updates, and the promises in the README and the Windows build."""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
from unittest import mock

import pytest

from conftest import ROOT
from teksql import APP_FORMER_NAME, APP_NAME, APP_VERSION, GITHUB_REPO, URL_GITHUB, URL_OVERSEER, config, updates
from teksql.settings import PAGE_SIZES, RECENT_MAX, Settings, legacy_look


def read(*rel) -> str:
    with open(os.path.join(ROOT, *rel), encoding="utf-8") as fh:
        return fh.read()


# ---- settings ------------------------------------------------------------------------------------
def test_defaults_are_offline_and_remember_the_database():
    s = Settings()
    assert s.check_updates_on_startup is False
    assert s.open_last_on_start is True and s.live_search is True and s.monospace_body is False
    assert s.page_size == 50 and s.page_size in PAGE_SIZES


def test_roundtrip(isolated_config):
    s = Settings(database_path="C:/x/chroma.sqlite3", page_size=100, monospace_body=True, live_search=False)
    s.save()
    t = Settings.load()
    assert t.to_dict() == s.to_dict()
    assert os.path.exists(isolated_config / "config.json")


def test_tolerant_loader():
    s = Settings.from_dict({"page_size": 33, "live_search": "yes", "recent_databases": "nope",
                            "window_geometry": "huge", "database_path": 5})
    assert s.page_size == 50 and s.live_search is True and s.recent_databases == []
    assert s.window_geometry == "" and s.database_path == ""


def test_broken_config_file_is_ignored(isolated_config):
    (isolated_config / "config.json").write_text("{not json", encoding="utf-8")
    assert Settings.load().to_dict() == Settings().to_dict()


def test_config_never_lives_beside_the_app(monkeypatch):
    monkeypatch.delenv("TEKSQL_CONFIG")
    monkeypatch.setenv("APPDATA", os.path.join(os.sep, "appdata"))
    assert config.config_path() == os.path.join(os.sep, "appdata", "TekTribe", "TekSQL", "config.json")
    assert not config.config_path().startswith(config.app_dir())


def test_remember_database_keeps_five_newest_first(isolated_config):
    s = Settings()
    for i in range(7):
        s.remember_database(f"C:/db{i}/chroma.sqlite3")
    s.remember_database("c:/DB3/chroma.sqlite3")        # same file, other capitals: moves to the front
    assert len(s.recent_databases) == RECENT_MAX
    assert s.recent_databases[0] == "c:/DB3/chroma.sqlite3"
    assert sum(p.casefold() == "c:/db3/chroma.sqlite3" for p in s.recent_databases) == 1
    s.save()
    assert Settings.load().recent_databases == s.recent_databases


def test_oldest_overseer_folder_key_still_works():
    assert Settings.from_dict({"overseer_folder": "D:/Overseer"}).last_folder == "D:/Overseer"


# ---- moving over from Oracle Viewer ---------------------------------------------------------------------
OLD = {"settings": {"database_path": "D:/o/chroma.sqlite3", "recent_databases": ["D:/o/chroma.sqlite3"],
                    "page_size": 100, "monospace_body": True, "theme": "emerald", "font_size": 14,
                    "ui_scale": 150, "font_family": "", "custom_accent": "#1FB88A"}}


@pytest.fixture
def old_config(tmp_path, monkeypatch):
    old = tmp_path / "OracleViewer" / "config.json"
    old.parent.mkdir()
    old.write_text(json.dumps(OLD), encoding="utf-8")
    monkeypatch.setenv("TEKSQL_LEGACY_CONFIG", str(old))
    return old


def test_old_oracle_viewer_settings_are_read_once_and_never_changed(old_config, isolated_config):
    before = old_config.read_bytes()
    mtime = os.path.getmtime(old_config)
    s = Settings.load()
    assert s.database_path == "D:/o/chroma.sqlite3" and s.page_size == 100 and s.monospace_body is True
    s.page_size = 25
    s.save()                                                   # writes TekSQL's own file...
    assert (isolated_config / "config.json").exists()
    assert old_config.read_bytes() == before and os.path.getmtime(old_config) == mtime   # ...never the old one
    assert Settings.load().page_size == 25                    # and from now on reads its own
    assert config.legacy() == {}


def test_old_look_is_handed_over_once_without_the_old_green_theme(old_config, isolated_config):
    pytest.importorskip("PySide6")
    from teksql.gui.app import hand_over_legacy_look
    from teksql.gui.theme import Appearance
    assert legacy_look() == {"font_family": "", "font_size": 14, "ui_scale": 150}
    assert hand_over_legacy_look(str(isolated_config)) is True
    ap = Appearance.load(isolated_config / "appearance.json")
    assert (ap.font_size, ap.ui_scale, ap.theme, ap.custom_accent) == (14, 150, "tektribe", "")
    (isolated_config / "appearance.json").write_text(json.dumps({"font_size": 20}), encoding="utf-8")
    assert hand_over_legacy_look(str(isolated_config)) is False          # never overwrites a look of its own
    assert Appearance.load(isolated_config / "appearance.json").font_size == 20


def test_no_old_config_means_nothing_to_hand_over(isolated_config):
    pytest.importorskip("PySide6")
    from teksql.gui.app import hand_over_legacy_look
    assert legacy_look() == {} and hand_over_legacy_look(str(isolated_config)) is False


# ---- updates -------------------------------------------------------------------------------------------
def test_versions():
    assert updates.is_newer("v0.3.0", "0.2.0")
    assert not updates.is_newer("v0.2.0", "0.2.0")
    assert not updates.is_newer("garbage", "0.2.0")


def _fake(payload=None, error=None):
    class Resp:
        def __enter__(s): return s
        def __exit__(s, *a): return False
        def read(s, n=-1): return json.dumps(payload).encode()

    def opener(req, timeout=0):
        if error:
            raise error
        return Resp()
    return mock.patch("urllib.request.urlopen", opener)


def test_newer_latest_and_errors():
    with _fake({"tag_name": "v9.0.0", "html_url": URL_GITHUB + "/releases/tag/v9.0.0"}):
        assert updates.check_latest().update_available
    with _fake({"tag_name": "v9.0.0", "html_url": "https://evil.example/x"}):
        assert updates.check_latest().url.startswith(URL_GITHUB)      # only our own repo pages
    with _fake({"tag_name": "v" + APP_VERSION}):
        assert updates.check_latest().status == updates.LATEST
    with _fake(error=urllib.error.URLError("offline")):
        assert updates.check_latest().status == updates.ERROR
    with _fake(error=urllib.error.HTTPError("u", 404, "nf", {}, None)):
        assert updates.check_latest().status == updates.NO_RELEASES


# ---- honesty: what the README promises ---------------------------------------------------------------------
def py_files():
    for base, _dirs, files in os.walk(os.path.join(ROOT, "teksql")):
        for name in files:
            if name.endswith(".py"):
                yield os.path.join(base, name)


def test_only_updates_py_touches_the_network():
    net = re.compile(r"\b(urllib|socket|http\.client|requests|httpx|ftplib|smtplib|telnetlib|QtNetwork)\b")
    for path in py_files():
        if os.path.basename(path) == "updates.py":
            continue
        with open(path, encoding="utf-8") as fh:
            code = "\n".join(l for l in fh.read().splitlines() if not l.strip().startswith(("#", '"""')))
        assert net.search(code) is None, path


def test_no_telemetry():
    for path in py_files():
        with open(path, encoding="utf-8") as fh:
            low = fh.read().lower()
        for word in ("telemetry.", "analytics", "sentry", "mixpanel", "posthog"):
            assert word not in low, (path, word)


def test_the_app_is_called_teksql_and_says_where_it_came_from():
    assert APP_NAME == "TekSQL" and APP_FORMER_NAME == "TekTribe Oracle Viewer"
    assert GITHUB_REPO == "Napistu69/TekTribe-Oracle-Viewer"          # the repo keeps its old name for now
    readme = read("README.md")
    assert "TekSQL" in readme and APP_FORMER_NAME in readme and GITHUB_REPO in readme
    assert "Chroma" in readme and "chroma.sqlite3" in readme


def test_project_links():
    assert URL_GITHUB == "https://github.com/Napistu69/TekTribe-Oracle-Viewer"
    assert URL_OVERSEER == "https://overseer.ae"


def test_version_is_in_one_place_and_everywhere():
    assert re.match(r"^\d+\.\d+\.\d+$", APP_VERSION)
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import version_info
    text = version_info.render()
    assert f"FileVersion', '{APP_VERSION}'" in text and "TekSQL.exe" in text
    assert re.search(rf"## \[{re.escape(APP_VERSION)}\]", read("CHANGELOG.md"))
    assert APP_VERSION in read("README.md")


def test_licence_is_mit_with_tektribe_copyright():
    text = read("LICENSE")
    assert text.startswith("MIT License") and "Copyright (c) 2026 TekTribe / Napištu" in text


def test_icons_exist_and_are_real():
    for rel in ("assets/icon.svg", "assets/icon.png", "assets/icon.ico", "assets/png/icon-512.png"):
        assert os.path.getsize(os.path.join(ROOT, rel)) > 500, rel
    with open(os.path.join(ROOT, "assets", "icon.ico"), "rb") as fh:
        head = fh.read(6)
    assert head[:4] == b"\x00\x00\x01\x00" and int.from_bytes(head[4:6], "little") >= 6


def test_icon_is_warm_not_the_old_emerald():
    svg = read("assets", "icon.svg").lower()
    for warm in ("#d9a441", "#e5573b"):
        assert warm in svg
    for cold in ("#1fb88a", "#00d4ff", "#8a2be2", "#ff00ff"):
        assert cold not in svg


# ---- the Windows build -------------------------------------------------------------------------------------
def test_windows_build_copies_what_the_tests_need_and_puts_licences_beside_the_exe():
    script = read("build_windows.ps1")
    for name in ("LICENSE", "NOTICE", "CHANGELOG.md", "README.md", "build_windows.ps1", "app.py", "teksql",
                 "assets", "tests", "tools", "teksql.spec", ".github"):
        assert '"' + name + '"' in script, name
    assert re.search(r'foreach \(\$f in @\("LICENSE", "NOTICE"\)\).*TekSQL', script)
    assert "C:\\TekTribe" in script                  # refuses to build inside his protected folders


def test_windows_build_leaves_out_what_teksql_does_not_use():
    spec = read("teksql.spec")
    for name in ('"tkinter"', '"PIL"', '"PySide6.QtNetwork"', '"opengl32sw.dll"', '"qt6network.dll"', '"qtuiotouchplugin.dll"'):
        assert name in spec, name
    assert 'name="TekSQL"' in spec and "NOTICE" in spec and "LICENSE" in spec


def test_notice_names_every_bundled_package():
    notice = read("NOTICE")
    for word in ("PySide6", "LGPL v3", "Python", "PSF", "SQLite"):
        assert word in notice, word
    for gone in ("tkinter", "Pillow", "mistune", "Pygments"):
        assert gone not in notice, gone
    assert "NOTICE" in read("README.md")


def test_requirements_are_open_source_and_pinned():
    run = read("requirements.txt")
    assert re.search(r"^PySide6-Essentials==6\.12\.1$", run, re.M)
    for line in run.splitlines():
        if line.strip() and not line.startswith("#"):
            assert "==" in line, line
    build = read("requirements-build.txt")
    assert "pyinstaller==" in build and "pytest==" in build


def test_ci_workflow_only_builds_and_tests():
    wf = read(".github", "workflows", "build-windows.yml")
    assert "contents: read" in wf and "contents: write" not in wf
    assert "action-gh-release" not in wf and "QT_QPA_PLATFORM: offscreen" in wf
    assert "python -m pytest tests" in wf and "teksql.spec" in wf
    assert not os.path.exists(os.path.join(ROOT, ".github", "workflows", "release-windows.yml"))
