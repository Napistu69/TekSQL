"""Make the README screenshots in docs/shots/ (TekTribe Ember theme), offscreen. Developer tool.

    QT_QPA_PLATFORM=offscreen python tools/make_shots.py
Uses a throwaway settings folder and the invented sample database from tests/make_fixture.py, so your own
settings and databases are never read or changed.
"""
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform.startswith("win"):
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts"))
TMP = tempfile.mkdtemp(prefix="teksql-shots-")
os.environ["TEKSQL_CONFIG"] = os.path.join(TMP, "config.json")
os.environ["TEKSQL_LEGACY_CONFIG"] = ""

from PySide6.QtCore import QCoreApplication, QEvent, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

OUT = os.path.join(ROOT, "docs", "shots")


def pump(secs=0.3):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.005)


def sample_db():
    import make_fixture
    db = os.path.join(TMP, "Oracle", "embeddings", "chroma.sqlite3")
    os.makedirs(os.path.dirname(db), exist_ok=True)
    make_fixture.build(db)
    return db


def window(db, width, height, font_size=10, ui_scale=100):
    from teksql.gui.theme import Appearance, ThemeManager, set_manager
    from teksql.gui.window import TekSQLWindow
    from teksql.settings import Settings
    set_manager(ThemeManager(Appearance(theme="tektribe", font_size=font_size, ui_scale=ui_scale),
                             os.path.join(TMP, "appearance.json")))
    win = TekSQLWindow(Settings(), autoload=False, startup_checks=False)
    win.resize(width, height)
    win.show()
    pump(0.1)
    if db:
        win.load_path(db, user=True)
    win.wait_idle(20)
    pump()
    return win


def search(win, text="lantern"):
    win.page.q.setText(text)
    win.run_search()
    win.wait_idle(20)
    win.select(0)
    pump(0.3)


def done(win):
    win.close()
    win.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def save(win, name):
    pump(0.2)
    path = os.path.join(OUT, name)
    win.grab().save(path)
    print(path)


def main():
    QApplication.instance() or QApplication([])
    QApplication.setStyle("Fusion")
    os.makedirs(OUT, exist_ok=True)
    db = sample_db()

    win = window(db, 1700, 1000)
    search(win)
    save(win, "wide.png")
    done(win)

    win = window(db, 1000, 1700, font_size=12, ui_scale=100)
    search(win)
    save(win, "narrow.png")
    done(win)

    win = window(db, 1600, 1000)
    search(win)
    win.open_settings("appearance")
    save(win, "settings.png")
    win.settings_panel.close_panel()
    win.navigate("about")
    save(win, "about.png")
    done(win)

    win = window(db, 2560, 1400, font_size=28, ui_scale=200)
    search(win)
    # scroll past the search card so the shot starts cleanly at the first result, not mid-line in the hint above it
    sb = win.page.scroll.verticalScrollBar()
    card = win.page.card
    page = win.page
    if page.split.orientation() == Qt.Vertical:
        # at 28 pt / 200% one result is taller than half the stacked area: give the results most of it
        total = sum(page.split.sizes())
        page.split.setSizes([round(total * 0.64), total - round(total * 0.64)])
        pump(0.2)
    sb.setValue(card.mapTo(page.scroll.widget(), card.rect().bottomLeft()).y() + 4)
    save(win, "large-text.png")
    done(win)


if __name__ == "__main__":
    main()
