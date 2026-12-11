"""Shared set-up: offscreen Qt, real fonts on Windows, settings in a temporary folder (never your real ones),
and windows that are really freed after each test so the GUI suite stays fast."""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":
    # Qt's offscreen mode on Windows looks for fonts only in its own (empty) folder and falls back to a nameless
    # font with odd, very wide letters, so layout tests would measure text no real screen shows. Point it at the
    # Windows fonts so the tests measure Segoe UI, as the real app does (lesson from TekPad, commit 310b9ab).
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """Every test gets its own empty settings folder, and the old Oracle Viewer settings are never read."""
    cfg = tmp_path / "config"
    cfg.mkdir()
    monkeypatch.setenv("TEKSQL_CONFIG", str(cfg / "config.json"))
    monkeypatch.setenv("TEKSQL_LEGACY_CONFIG", "")
    yield cfg


@pytest.fixture(scope="session")
def fixture_db(tmp_path_factory):
    """The invented sample Chroma database (same tables as a real one). Built once; tests only read it."""
    from make_fixture import build
    path = tmp_path_factory.mktemp("db") / "chroma.sqlite3"
    facts = build(str(path))
    return str(path), facts


@pytest.fixture(scope="session")
def app():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    a = QApplication.instance() or QApplication([])
    a.setStyle("Fusion")
    return a


def pump(secs: float = 0.15):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    end = time.monotonic() + secs
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def flush_deletes():
    """Really delete widgets queued with deleteLater(). processEvents() alone never does this outside a running
    event loop, so closed windows would pile up and every later test would get slower."""
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def look(isolated_config, font_size=10, ui_scale=100, theme="tektribe"):
    """Set the glass kit's look (theme, text size in points, interface scale in %) for the next window."""
    from teksql.gui.theme import Appearance, ThemeManager, set_manager
    set_manager(ThemeManager(Appearance(theme=theme, font_size=font_size, ui_scale=ui_scale),
                             isolated_config / "appearance.json"))


@pytest.fixture
def make_window(app, isolated_config):
    """make_window(db=None, width=1400, height=900, font_size=10, ui_scale=100, **settings)."""
    made = []

    def build(db=None, width=1400, height=900, font_size=10, ui_scale=100, **settings):
        from teksql.gui.theme.wheel import install_wheel_router
        from teksql.gui.window import TekSQLWindow
        from teksql.settings import Settings
        look(isolated_config, font_size, ui_scale)
        s = Settings()
        for k, v in settings.items():
            setattr(s, k, v)
        win = TekSQLWindow(s, autoload=False, startup_checks=False)
        win.resize(width, height)
        win.show()
        install_wheel_router()
        pump(0.05)
        if db:
            assert win.load_path(db, user=True)
        assert win.wait_idle(20)
        pump()
        made.append(win)
        return win

    build.keep = made.append

    yield build
    import shiboken6
    for w in made:
        if not shiboken6.isValid(w):
            continue
        w.close()
        w.deleteLater()
    flush_deletes()
    pump(0.02)
    flush_deletes()
