"""Nothing overlaps, nothing is cut short, and nothing scrolls sideways, from a narrow window up to 28 pt text
at 200% on a 4K screen.

Offscreen. Window sizes are logical pixels: 2560 is a 4K screen at 150%; 2100 stands in for Windows fonts that
run ~13% wider than the box's (and at 28 pt/200% leaves the page only ~1000 px beside the sidebar). The database
path above the search box is the one control allowed to end in "…" (the whole path is in its tooltip).
"""
import shutil

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QFontMetrics  # noqa: E402
from PySide6.QtWidgets import (QComboBox, QLabel, QLayout, QPushButton, QStyle,  # noqa: E402
                               QStyleOptionComboBox, QWidget)

from conftest import pump  # noqa: E402

FONT_MAX, SCALE_MAX = 28, 200
BIG = [(2560, 1400), (2100, 1400)]


# ---- helpers ------------------------------------------------------------------------------------
def shown(w: QWidget) -> bool:
    return w.isVisible() and w.width() > 0 and w.height() > 0


def layout_widgets(lay: QLayout) -> list[QWidget]:
    """Every widget a layout places, through nested layouts (they all share one parent widget)."""
    out = []
    for i in range(lay.count()):
        item = lay.itemAt(i)
        if item.widget() is not None:
            out.append(item.widget())
        elif item.layout() is not None:
            out += layout_widgets(item.layout())
    return out


def overlaps(root: QWidget) -> list[str]:
    bad = []
    for w in [root] + root.findChildren(QWidget):
        if not shown(w) or w.layout() is None:
            continue
        kids = [k for k in layout_widgets(w.layout()) if shown(k)]
        for i, a in enumerate(kids):
            for b in kids[i + 1:]:
                if a.geometry().adjusted(0, 0, -1, -1).intersects(b.geometry().adjusted(0, 0, -1, -1)):
                    bad.append(f"{describe(a)} overlaps {describe(b)}")
    return bad


def describe(w: QWidget) -> str:
    t = w.text() if hasattr(w, "text") and callable(w.text) else ""
    return f"{type(w).__name__}({t!r})" if t else (w.accessibleName() or type(w).__name__)


def cut_short(root: QWidget, allowed=()) -> list[str]:
    """Controls whose words do not fit, so they would be clipped or end in '…'."""
    from teksql.gui.theme.widgets import ElidedLabel, IconTextButton, NavButton, SegmentedControl
    bad = []
    for w in [root] + root.findChildren(QWidget):
        if not shown(w) or w in allowed:
            continue
        if isinstance(w, ElidedLabel):
            if QFontMetrics(w.font()).horizontalAdvance(w._full) > w.width():
                bad.append(f"ElidedLabel {w._full!r}")
        elif isinstance(w, QLabel):
            if w.text() and not w.wordWrap() and w.textFormat() != 1 and "<" not in w.text():
                need = QFontMetrics(w.font()).horizontalAdvance(w.text())
                if need > w.contentsRect().width() + 1:
                    bad.append(f"label {w.text()!r} needs {need}px, has {w.contentsRect().width()}px")
        elif isinstance(w, IconTextButton):
            if w.width() < w.sizeHint().width() - 1:
                bad.append(f"button {w._label!r}")
        elif isinstance(w, QPushButton) and w.text():
            if w.width() < w.sizeHint().width() - 1:
                bad.append(f"button {w.text()!r}")
        elif isinstance(w, SegmentedControl):
            if w._seg_widths(w.width()) != w._natural_widths():
                bad.append(f"segments {[t for _, t in w.items]}")
        elif isinstance(w, NavButton):
            ok = (w.toolTip() == w.text()) if w.icon_only_mode else w.text_room() >= w.label_width()
            if not ok:
                bad.append(f"nav {w.text()!r}")
        elif isinstance(w, QComboBox):
            opt = QStyleOptionComboBox()
            w.initStyleOption(opt)
            field = w.style().subControlRect(QStyle.CC_ComboBox, opt, QStyle.SC_ComboBoxEditField, w)
            if QFontMetrics(w.font()).horizontalAdvance(w.currentText()) > field.width() + 1:
                bad.append(f"combo {w.currentText()!r} is cut ({field.width()}px for its text)")
    return bad


def page_rect(page, w: QWidget) -> QRect:
    return QRect(w.mapTo(page, QPoint(0, 0)), w.size())



def scene(make_window, fixture_db, tmp_path, **kw):
    """The busiest search page: a long path, a query with highlights, two filters, a result selected."""
    deep = tmp_path / ("a_really_long_folder_name_" * 4) / "embeddings" / "chroma"
    deep.mkdir(parents=True, exist_ok=True)
    db = deep / "chroma.sqlite3"
    shutil.copy(fixture_db[0], db)
    win = make_window(str(db), **kw)
    win.page.q.setText("lantern")
    win.run_search()
    win.add_filter()
    win.set_filter(0, key="status")
    pump(0.05)
    win.set_filter(0, value="stable")
    win.add_filter()
    win.select(0)
    pump(0.2)
    return win


def search_problems(win):
    page = win.page
    bad = []
    if page.scroll.horizontalScrollBar().maximum() != 0:
        bad.append(f"the search page scrolls sideways by {page.scroll.horizontalScrollBar().maximum()}px")
    bad += overlaps(page)
    bad += cut_short(page, allowed={page.path})
    bad += cut_short(win.titlebar)
    return bad


# ---- narrow windows -------------------------------------------------------------------------------------
@pytest.mark.parametrize("width", [900, 1000])
def test_narrow_window_stacks_results_over_the_passage(make_window, fixture_db, tmp_path, width):
    win = scene(make_window, fixture_db, tmp_path, width=width, height=900)
    assert win.width() == width
    page = win.page
    assert page.split.orientation() == Qt.Vertical, "results and passage should stack in a narrow window"
    assert search_problems(win) == []
    assert page.path.toolTip() == win.db.path


def test_wide_window_puts_them_side_by_side_and_back_again(make_window, fixture_db, tmp_path):
    win = scene(make_window, fixture_db, tmp_path, width=1700, height=1000)
    page = win.page
    assert page.split.orientation() == Qt.Horizontal
    assert search_problems(win) == []
    for w in (900, 1700, 1000, 2400):
        win.resize(w, 1000)
        pump(0.1)
        assert search_problems(win) == [], w


def test_normal_text_shows_the_long_labels(make_window, fixture_db):
    win = make_window(fixture_db[0], width=1800, height=1000)
    assert win.page.btn_find._label == "Find database in folder…"
    assert "(" in win.page.coll.currentText()                      # collection counts are shown


# ---- large text: 28 pt at 200% -------------------------------------------------------------------------
@pytest.mark.parametrize("width,height", BIG)
def test_search_page_at_large_text_neither_overlaps_nor_cuts(make_window, fixture_db, tmp_path, width, height):
    win = scene(make_window, fixture_db, tmp_path, width=width, height=height, font_size=FONT_MAX, ui_scale=SCALE_MAX)
    assert win.page.filters_holder.isVisible() and len(win.page.filter_rows) == 2
    assert search_problems(win) == []
    win.page.scroll.ensureWidgetVisible(win.page.btn_copy_path)
    pump(0.05)
    b = win.page.btn_copy_path
    hit = win.childAt(b.mapTo(win, b.rect().center()))
    assert hit is b or b.isAncestorOf(hit), "the copy buttons must be reachable at big text"


@pytest.mark.parametrize("width,height", BIG)
def test_empty_page_at_large_text(make_window, width, height):
    win = make_window(width=width, height=height, font_size=FONT_MAX, ui_scale=SCALE_MAX)
    assert win.page.empty.isVisible()
    assert search_problems(win) == []


@pytest.mark.parametrize("width,height,font,scale", [(w, h, FONT_MAX, SCALE_MAX) for w, h in BIG] + [(1600, 1000, 10, 100)])
def test_settings_pages_at_large_text(make_window, fixture_db, width, height, font, scale):
    win = make_window(fixture_db[0], width=width, height=height, font_size=font, ui_scale=scale,
                      recent_databases=[fixture_db[0], "C:\\TekTribe\\Overseer\\akashic_research\\chroma.sqlite3"])
    for key in ("general", "database", "appearance", "updates"):
        win.open_settings(key)
        pump(0.15)
        panel = win.settings_panel
        sa = panel.pages[key]
        assert sa.horizontalScrollBar().maximum() == 0, f"settings page {key} is wider than the window"
        assert overlaps(sa.widget()) == [], key
        assert cut_short(sa.widget()) == [], key
        navs = list(panel.nav_buttons.values())
        assert cut_short(navs[0].parentWidget()) == [], key


@pytest.mark.parametrize("width,height", BIG + [(1100, 800)])
def test_about_page_at_large_text(make_window, fixture_db, width, height):
    big = width >= 2000
    win = make_window(fixture_db[0], width=width, height=height,
                      font_size=FONT_MAX if big else 10, ui_scale=SCALE_MAX if big else 100)
    win.navigate("about")
    pump(0.15)
    about = win.pages["about"]
    assert about.scroll.horizontalScrollBar().maximum() == 0
    assert overlaps(about) == [] and cut_short(about) == []


@pytest.mark.parametrize("width,height", BIG)
def test_messages_and_the_picker_fit_inside_the_window(make_window, fixture_db, tmp_path, width, height):
    for name in ("one", "two"):
        (tmp_path / name).mkdir()
        shutil.copy(fixture_db[0], tmp_path / name / "chroma.sqlite3")
    win = make_window(width=width, height=height, font_size=FONT_MAX, ui_scale=SCALE_MAX)
    win.show_message("Couldn't find a database", "There's no Chroma database (chroma.sqlite3) anywhere inside "
                     + "C:\\TekTribe\\" + "a_long_folder\\" * 6, buttons=[("Choose another folder", "ghost", None), ("OK", "primary", None)])
    pump(0.15)
    box = win.message
    panel = box.panel
    assert QRect(panel.mapTo(win, QPoint(0, 0)), panel.size()).right() <= win.width()
    assert panel.width() <= win.width() and cut_short(panel) == [] and overlaps(panel) == []
    box.buttons[-1].click()
    pump(0.1)
    win.start_folder_scan(str(tmp_path))
    assert win.wait_idle()
    pump(0.2)
    picker = win.picker
    assert picker is not None
    card = picker.panel
    assert card.mapTo(win, QPoint(0, 0)).x() >= 0 and card.mapTo(win, QPoint(card.width(), 0)).x() <= win.width()
    assert cut_short(card) == [] and overlaps(card) == []


def test_the_tests_measure_real_fonts(app):
    """The layout tests are only meaningful if text is measured with a real font (see conftest.py)."""
    from PySide6.QtGui import QFontDatabase, QFontInfo
    assert QFontDatabase.families(), "no fonts found: the layout tests would measure a fallback font"
    from teksql.gui.theme.manager import manager
    assert QFontInfo(manager().ui_font(1.0, 400)).family() in QFontDatabase.families()
