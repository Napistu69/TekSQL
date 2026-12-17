"""TekSQL's screens: the search page (database bar, search card, results, passage, fields, status) and About,
plus the in-window database picker.

Every row that holds several controls wraps (flow layout), so at big text sizes controls move onto a new line
instead of sliding under each other. Results and the passage sit side by side on a wide window and stack on a
narrow one. The whole page scrolls (downwards only) as a last resort when the window is too short.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QTextDocument
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QLineEdit, QListView, QListWidget, QListWidgetItem,
                               QSizePolicy, QSplitter, QStackedWidget, QStyle, QStyledItemDelegate, QTextBrowser,
                               QVBoxLayout, QWidget)

from .. import APP_FORMER_NAME, APP_VERSION, GITHUB_REPO
from ..describe import describe
from ..oracle_db import make_snippet
from .parts import LabeledToggle, breakable, esc, flow_box, marked, solid
from .theme.brand import AppLogo, SplitTitle
from .theme.flowlayout import FlowLayout
from .theme.layout import SideBySide, pad, px, scroll_page, scrolled
from .theme.manager import css_color, manager
from .theme.widgets import (AppMark, ElidedLabel, FitCombo, GlassPanel, button, ibutton, icon_only, label)

TITLE_ROLES = ("action", "danger")          # Ember: "Tek" in the theme's gold button colour, "SQL" in its ember red
THEME_TITLE_ROLES = {"jungle": ("action", "text")}   # Jungle: "Tek" in spring green #00FF7F, "SQL" in white


def title_roles() -> tuple[str, str]:
    """The two colours of the split title for the current theme (the same pairs TekCast uses)."""
    from .theme import manager
    return THEME_TITLE_ROLES.get(manager().appearance.theme, TITLE_ROLES)
MODE_LABELS = {"all": "all words", "any": "any word", "phrase": "exact phrase"}
ORDER_LABELS = {"best": "best match first", "oldest": "oldest first", "newest": "newest first"}
OPS = ("is", "contains")
PICK_FIELD = "Pick a field…"
NARROW = 980                                 # below this many (text-scaled) px the results stack above the passage
COMPACT = 1150                               # below this the long labels switch to their short forms (never "…")
FIND_LONG, FIND_SHORT = "Find database in folder…", "Find in folder…"
ORDER_SHORT = {"best": "best match", "oldest": "oldest", "newest": "newest"}


def title_widget(role: str | None = None) -> SplitTitle:
    t = SplitTitle("Tek", "SQL", first_role=title_roles()[0], second_role=title_roles()[1])
    if role:
        t.setProperty("role", role)
    return t


def text_browser() -> QTextBrowser:
    b = QTextBrowser()
    b.setOpenLinks(False)
    b.setReadOnly(True)
    b.setFrameShape(QTextBrowser.NoFrame)
    b.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    t = manager().theme
    b.setStyleSheet(f"QTextBrowser {{ background: transparent; border: none; color: {t.text}; "
                    f"selection-background-color: {t.accent}; selection-color: {t.accent_text}; }}")
    return b


def labelled(text: str, control: QWidget) -> QWidget:
    """A word and its control; the control drops under the word when the row is narrow."""
    box, f = flow_box(px(8))
    lb = label(text, "dim")
    lb.setMinimumHeight(control.sizeHint().height())          # centred on the control's height
    lb.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    f.addWidget(lb)
    f.addWidget(control)
    box.word = lb
    return box


# ---- results list ----------------------------------------------------------------------------------------
class ResultDelegate(QStyledItemDelegate):
    """Draws each result (title, details line, excerpt with the search words in gold) as wrapped rich text."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self._cache: dict = {}

    def clear(self):
        self._cache.clear()

    def _doc(self, index, width: int) -> QTextDocument:
        key = (index.row(), width)
        doc = self._cache.get(key)
        if doc is None:
            doc = QTextDocument()
            doc.setDefaultFont(self.view.font())
            doc.setDocumentMargin(px(10))
            doc.setHtml(index.data(Qt.UserRole) or "")
            doc.setTextWidth(max(60, width))
            self._cache[key] = doc
        return doc

    def _width(self) -> int:
        return max(60, self.view.viewport().width() - 2)

    def sizeHint(self, option, index):
        w = self._width()
        return QSize(w, int(self._doc(index, w).size().height()) + px(6))

    def paint(self, painter, option, index):
        t = manager().theme
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        r = QRectF(option.rect).adjusted(2, 2, -2, -2)
        rad = min(px(10), 14)
        if option.state & QStyle.State_Selected:
            painter.setPen(QPen(css_color(t.border_hot), 1.2))
            painter.setBrush(css_color(t.select_bg))
            painter.drawRoundedRect(r, rad, rad)
        elif option.state & QStyle.State_MouseOver:
            painter.setPen(Qt.NoPen)
            painter.setBrush(css_color(t.hover_bg))
            painter.drawRoundedRect(r, rad, rad)
        doc = self._doc(index, self._width())
        painter.translate(option.rect.topLeft())
        doc.drawContents(painter)
        painter.restore()


class ResultsList(QListWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setAccessibleName("Results")
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setResizeMode(QListView.Adjust)
        self.setUniformItemSizes(False)
        self.setWordWrap(True)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setMouseTracking(True)
        self.setFrameShape(QListWidget.NoFrame)
        self.setStyleSheet("QListWidget { background: transparent; border: none; outline: 0; }"
                           "QListWidget::item { background: transparent; }")
        self.delegate = ResultDelegate(self)
        self.setItemDelegate(self.delegate)
        self._last_w = -1

    def fill(self, rows: list[str]):
        self.delegate.clear()
        self.blockSignals(True)
        self.clear()
        for html_ in rows:
            it = QListWidgetItem()
            it.setData(Qt.UserRole, html_)
            self.addItem(it)
        self.blockSignals(False)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.viewport().width() != self._last_w:
            self._last_w = self.viewport().width()
            self.delegate.clear()
            self.doItemsLayout()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_PageDown:
            self.win.go_page(1)
        elif e.key() == Qt.Key_PageUp:
            self.win.go_page(-1)
        else:
            super().keyPressEvent(e)


def result_html(n: int, hit, terms) -> str:
    t = manager().theme
    d = describe(hit)
    snip, spans = make_snippet(hit.document, terms)
    return (f'<div style="color:{solid(t.action)}; font-weight:600;">{n}.&nbsp; {esc(d.title)}</div>'
            f'<div style="color:{solid(t.text_dim)};">{esc(d.subtitle)}</div>'
            f'<div style="color:{solid(t.text)}; margin-top:4px;">{marked(snip, spans)}</div>')


# ---- the search page ---------------------------------------------------------------------------------------
class EmptyState(QWidget):
    def __init__(self, win):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(pad(16), pad(16), pad(16), pad(16))
        v.addStretch(1)
        self.heading = label("", "h2", wrap=True)
        self.heading.setAlignment(Qt.AlignCenter)
        v.addWidget(self.heading)
        self.text = label("", "dim", wrap=True)
        self.text.setAlignment(Qt.AlignCenter)
        v.addWidget(self.text)
        self.buttons, f = flow_box(px(10))
        self.open = ibutton("Open database…", "folder", "primary")
        self.find = ibutton(FIND_LONG, "search")
        self.find.setToolTip(FIND_LONG)
        for b in (self.open, self.find):
            b.keep_full_text = True
            f.addWidget(b)
        self.open.clicked.connect(win.open_database)
        self.find.clicked.connect(win.find_database_in_folder)
        hold = QHBoxLayout()
        hold.addStretch(1)
        hold.addWidget(self.buttons)
        hold.addStretch(1)
        v.addLayout(hold)
        v.addStretch(2)

    def show_text(self, heading: str, text: str, buttons: bool):
        self.heading.setText(heading)
        self.text.setText(breakable(text))
        self.text.setVisible(bool(text))
        self.buttons.setVisible(buttons)


class FilterRow(QWidget):
    """One filter: field, is / contains, value (pick or type), how many values, remove."""

    def __init__(self, win, i: int, names: list[str]):
        super().__init__()
        self.win, self.i = win, i
        st = win.filters[i]
        h = QVBoxLayout(self)
        h.setContentsMargins(0, px(4), 0, 0)
        box, f = flow_box(px(8))
        word = label("Filter", "dim")
        self.key = FitCombo()
        self.key.setAccessibleName("Filter field")
        self.key.addItems([PICK_FIELD] + names)
        self.key.setCurrentIndex(names.index(st.key) + 1 if st.key in names else 0)
        self.op = FitCombo()
        self.op.setAccessibleName("Filter match")
        self.op.addItems(list(OPS))
        self.op.setCurrentIndex(OPS.index(st.op) if st.op in OPS else 0)
        self.value = FitCombo()
        self.value.setAccessibleName("Filter value")
        self.value.setEditable(True)
        self.value.setInsertPolicy(FitCombo.NoInsert)
        self.value.setMinimumWidth(pad(150))
        self.remove = icon_only("close", "Remove this filter")
        self.remove.setAccessibleName("Remove filter")
        word.setMinimumHeight(self.key.sizeHint().height())
        word.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        for w in (word, self.key, self.op, self.value, self.remove):
            f.addWidget(w)
        h.addWidget(box)
        self.hint = label("", "caption")
        h.addWidget(self.hint)
        self._fill_values(st)
        self.value.setEditText(st.value)
        self.key.activated.connect(lambda j: win.set_filter(self.i, key="" if j == 0 else self.key.itemText(j)))
        self.op.activated.connect(lambda j: win.set_filter(self.i, op=OPS[j]))
        self.value.activated.connect(lambda j: win.set_filter(self.i, value=self.value.itemText(j)))
        self.value.lineEdit().textEdited.connect(lambda text: win.set_filter(self.i, value=text, typed=True))
        self.value.lineEdit().returnPressed.connect(lambda: win.run_search())
        self.remove.clicked.connect(lambda: win.remove_filter(self.i))

    def _fill_values(self, st):
        self.value.blockSignals(True)
        self.value.clear()
        if not st.key or self.win.db is None:
            self.hint.setText("Pick a field to filter on")
        else:
            vals, distinct = self.win.db.field_values(st.key, self.win.collection)
            self.value.addItems([v for v, _ in vals])
            self.hint.setText(f"{distinct:,} different value{'s' if distinct != 1 else ''}"
                              + ("" if distinct <= len(vals) else f", showing the {len(vals)} most common"))
        self.value.setEditText(st.value)
        self.value.blockSignals(False)
        self.value.updateGeometry()


class SearchPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        inner = QWidget()
        self.scroll = scrolled(inner)
        outer.addWidget(self.scroll)
        v = QVBoxLayout(inner)
        side = min(pad(16), 24)          # at big text the room goes to the controls, not the frame
        v.setContentsMargins(side, pad(10), side, pad(10))
        v.setSpacing(px(8))

        # database bar
        self.db_row, f = flow_box(px(10))
        self.btn_open = ibutton("Open database…", "folder", "primary")
        self.btn_find = ibutton(FIND_LONG, "search")
        self.btn_recent = button("Recent ▾", "flat")
        for b in (self.btn_open, self.btn_find, self.btn_recent):
            b.keep_full_text = True
            f.addWidget(b)
        self.btn_open.setToolTip("Open a Chroma database file (Ctrl+O)")
        self.btn_find.setToolTip("Look through a folder (and the folders inside it) for Chroma databases")
        self.btn_open.clicked.connect(win.open_database)
        self.btn_find.clicked.connect(win.find_database_in_folder)
        self.btn_recent.clicked.connect(lambda: win.recent_menu(self.btn_recent))
        v.addWidget(self.db_row)
        info = QHBoxLayout()
        info.setSpacing(px(12))
        self.chip = label("", chip="accent")
        # The open file's path is the one text allowed to end in "…" (the whole path is in its tooltip).
        self.path = ElidedLabel("")
        self.path.setProperty("role", "caption")
        info.addWidget(self.chip, 0, Qt.AlignVCenter)
        info.addWidget(self.path, 1, Qt.AlignVCenter)
        v.addLayout(info)
        self.snapshot_note = label("", "caption", wrap=True)
        v.addWidget(self.snapshot_note)

        # search card
        self.card = GlassPanel("card", 14)
        cv = QVBoxLayout(self.card)
        cv.setContentsMargins(min(pad(14), 22), pad(12), min(pad(14), 22), pad(12))
        cv.setSpacing(px(8))
        qrow = QHBoxLayout()
        qrow.setSpacing(px(10))
        self.q = QLineEdit()
        self.q.setAccessibleName("Search words")
        self.q.setPlaceholderText("Type words to search…")
        self.q.setClearButtonEnabled(True)
        self.q.setMinimumWidth(px(60))
        self.btn_search = ibutton("Search", "search", "primary")
        self.btn_search.keep_full_text = True
        qrow.addWidget(self.q, 1)
        qrow.addWidget(self.btn_search)
        cv.addLayout(qrow)
        self.opt_row, of = flow_box(px(14))
        self.coll = FitCombo()
        self.coll.setAccessibleName("Collection")
        self.mode = FitCombo()
        self.mode.setAccessibleName("Match")
        self.mode.addItems(list(MODE_LABELS.values()))
        self.order = FitCombo()
        self.order.setAccessibleName("Order")
        self.order.addItems(list(ORDER_LABELS.values()))
        self.btn_add_filter = button("+ Add filter")
        self.btn_clear = button("Clear", "flat")
        for b in (self.btn_add_filter, self.btn_clear):
            b.keep_full_text = True
        self.mode_box = labelled("Match", self.mode)
        self.order_box = labelled("Order", self.order)
        for w in (self.coll, self.mode_box, self.order_box, self.btn_add_filter, self.btn_clear):
            of.addWidget(w)
        cv.addWidget(self.opt_row)
        self.filters_holder = QWidget()
        self.filters_box = QVBoxLayout(self.filters_holder)
        self.filters_box.setContentsMargins(0, 0, 0, 0)
        self.filters_box.setSpacing(px(4))
        cv.addWidget(self.filters_holder)
        cv.addWidget(label("Part of a word counts: “myk” finds “Mykes”. Capitals don't matter. Results update as you "
                           "type; Enter searches at once.", "caption", wrap=True))
        v.addWidget(self.card)

        # results | passage
        self.split = QSplitter(Qt.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(max(6, px(6)))
        self.results_panel = GlassPanel("panel", 14)
        rv = QVBoxLayout(self.results_panel)
        rv.setContentsMargins(pad(6), pad(6), pad(6), pad(8))
        rv.setSpacing(px(6))
        self.results_stack = QStackedWidget()
        self.results = ResultsList(win)
        self.empty = EmptyState(win)
        self.results_stack.addWidget(self.results)
        self.results_stack.addWidget(self.empty)
        rv.addWidget(self.results_stack, 1)
        self.pager, pf = flow_box(px(10))
        self.btn_prev = button("◀ Previous")
        self.pager_label = label("", "caption")
        self.pager_label.setMinimumHeight(self.btn_prev.sizeHint().height())
        self.pager_label.setAlignment(Qt.AlignVCenter)
        self.pager_label.setWordWrap(False)
        self.btn_next = button("Next ▶")
        for w in (self.btn_prev, self.pager_label, self.btn_next):
            if hasattr(w, "keep_full_text"):
                w.keep_full_text = True
            pf.addWidget(w)
        rv.addWidget(self.pager)

        self.detail_panel = GlassPanel("panel", 14)
        dv = QVBoxLayout(self.detail_panel)
        dv.setContentsMargins(pad(8), pad(6), pad(8), pad(8))
        dv.setSpacing(px(6))
        self.detail_split = QSplitter(Qt.Vertical)
        self.detail_split.setChildrenCollapsible(False)
        self.passage = text_browser()
        self.passage.setAccessibleName("Passage")
        self.fields = text_browser()
        self.fields.setAccessibleName("All fields")
        self.detail_split.addWidget(self.passage)
        self.detail_split.addWidget(self.fields)
        self.detail_split.setStretchFactor(0, 3)
        self.detail_split.setStretchFactor(1, 2)
        dv.addWidget(self.detail_split, 1)
        self.copy_row, cf = flow_box(px(8))
        self.btn_copy_text = button("Copy text")
        self.btn_copy_all = button("Copy with details")
        self.btn_copy_path = button("Copy file path", "flat")
        self.mono = LabeledToggle("Monospace text", win.settings.monospace_body,
                                  "Show the passage in a monospaced font so ASCII diagrams line up")
        self.copied = label("", "accent")
        self.copied.setWordWrap(False)
        for b in (self.btn_copy_text, self.btn_copy_all, self.btn_copy_path):
            b.keep_full_text = True
        for w in (self.btn_copy_text, self.btn_copy_all, self.btn_copy_path, self.mono, self.copied):
            cf.addWidget(w)
        dv.addWidget(self.copy_row)
        self.split.addWidget(self.results_panel)
        self.split.addWidget(self.detail_panel)
        self.split.setStretchFactor(0, 1)
        self.split.setStretchFactor(1, 1)
        self.split.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        v.addWidget(self.split, 1)

        # status and links
        self.status = label("", "caption", wrap=True)
        self.status.setAccessibleName("Status")
        v.addWidget(self.status)
        self.links, lf = flow_box(px(10))
        self.btn_update = button("", "flat")
        self.btn_update.keep_full_text = True
        self.btn_update.setStyleSheet(f"color: {manager().theme.action};")
        self.gh = button("GitHub", "flat")
        self.ov = button("overseer.ae", "flat")
        for b in (self.btn_update, self.gh, self.ov):
            b.keep_full_text = True
            lf.addWidget(b)
        v.addWidget(self.links)

        self.q.returnPressed.connect(win.run_search)
        self.q.textEdited.connect(win.query_typed)
        self.btn_search.clicked.connect(lambda: win.run_search())
        self.coll.activated.connect(lambda i: win.set_collection(win.coll_labels[i][1] if i < len(win.coll_labels) else None))
        self.mode.activated.connect(lambda i: win.set_mode(list(MODE_LABELS)[i]))
        self.order.activated.connect(lambda i: win.set_order(list(ORDER_LABELS)[i]))
        self.btn_add_filter.clicked.connect(win.add_filter)
        self.btn_clear.clicked.connect(win.clear_search)
        self.results.currentRowChanged.connect(lambda r: win.select(r) if r >= 0 else None)
        self.btn_prev.clicked.connect(lambda: win.go_page(-1))
        self.btn_next.clicked.connect(lambda: win.go_page(1))
        self.btn_copy_text.clicked.connect(win.copy_text)
        self.btn_copy_all.clicked.connect(win.copy_details)
        self.btn_copy_path.clicked.connect(win.copy_path)
        self.mono.toggled.connect(win.set_monospace)
        self.btn_update.clicked.connect(win.open_release_page)
        self.gh.clicked.connect(lambda: win.open_link(win.URL_GITHUB))
        self.ov.clicked.connect(lambda: win.open_link(win.URL_OVERSEER))
        self._relayout()

    def body_min_height(self) -> int:
        return max(420, pad(330)) if self.split.orientation() == Qt.Horizontal else max(640, pad(560))

    def _relayout(self):
        compact = self.width() < px(COMPACT)
        if compact != self.win.compact:
            self.win.set_compact(compact, self)
        narrow = self.width() < px(NARROW)
        want = Qt.Vertical if narrow else Qt.Horizontal
        if self.split.orientation() != want:
            self.split.setOrientation(want)
        self.split.setMinimumHeight(self.body_min_height())

    def resizeEvent(self, e):
        self._relayout()
        super().resizeEvent(e)


# ---- About -------------------------------------------------------------------------------------------------
class AboutPage(QWidget):
    BUILT_ON = [("Qt for Python (PySide6)", "LGPL", "The windows and controls you see"),
                ("SQLite (through Python)", "Public domain", "Reads the database file, read-only"),
                ("Python", "PSF", "The language TekSQL is written in")]

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        root = scroll_page(self, 8)
        wrap = QHBoxLayout()
        wrap.addStretch(1)
        card = GlassPanel("panel", 20)
        card.setMaximumWidth(px(780))
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        wrap.addWidget(card, 100)
        wrap.addStretch(1)
        root.addLayout(wrap)
        root.addStretch(1)
        v = QVBoxLayout(card)
        side = min(pad(24), 28)
        v.setContentsMargins(side, pad(28), side, pad(26))
        v.setSpacing(px(8))
        logo = AppLogo(win.logo_path, 68)
        col_holder = QWidget()
        col = QVBoxLayout(col_holder)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(3)
        row = FlowLayout(spacing=10)
        self.title = title_widget("h1")
        row.addWidget(self.title)
        row.addWidget(label(f"v{APP_VERSION}", chip="accent"))
        col.addLayout(row)
        col.addWidget(label("Search and browse your local Chroma databases (the Oracle corpus, agent memory and "
                            "any other chroma.sqlite3) yourself. Read-only: the database is never changed. "
                            "MIT licence, no tracking, no account.", "dim", wrap=True))
        col.addWidget(label(f"Formerly {APP_FORMER_NAME}. The GitHub project is now "
                            f"{GITHUB_REPO}; links to the old name still lead there.", "faint", wrap=True))
        v.addWidget(SideBySide(logo if logo.has_image() else AppMark(68, "grid"), col_holder, min_main=300, spacing=20))
        v.addSpacing(px(10))
        v.addWidget(label("THIS COMPUTER", "eyebrow"))
        self.info = {}
        for key, name in (("database", "Database"), ("settings", "Settings folder"), ("display", "Display")):
            v.addWidget(label(name, "title"))
            lb = label("", "caption", wrap=True)
            lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.info[key] = lb
            v.addWidget(lb)
        v.addSpacing(px(10))
        v.addWidget(label("BUILT ON", "eyebrow"))
        for name, lic, why in self.BUILT_ON:
            r = FlowLayout(spacing=px(14))
            r.setContentsMargins(0, px(7), 0, px(7))
            r.addWidget(label(name, "title"))
            r.addWidget(label(why, "caption"))
            r.addWidget(label(lic, chip="accent"))
            holder = QWidget()
            holder.setLayout(r)
            v.addWidget(holder)
        v.addSpacing(px(6))
        v.addWidget(label("TekSQL only goes online when you ask it to check for updates (one question to GitHub, "
                          "nothing about you or your database is sent). The start-up check is off unless you switch "
                          "it on in Settings.", "faint", wrap=True))
        v.addSpacing(px(12))
        row = FlowLayout(spacing=10)
        self.gh = ibutton("GitHub", "link", "primary")
        self.ov = ibutton("overseer.ae", "link")
        self.up = ibutton("Check for updates", "retry")
        self.copy = ibutton("Copy details", "paste")
        for b in (self.gh, self.ov, self.up, self.copy):
            b.keep_full_text = True
            row.addWidget(b)
        self.gh.clicked.connect(lambda: win.open_link(win.URL_GITHUB))
        self.ov.clicked.connect(lambda: win.open_link(win.URL_OVERSEER))
        self.up.clicked.connect(lambda: win.check_updates(manual=True))
        self.copy.clicked.connect(win.copy_about_details)
        v.addLayout(row)
        self.update_status = label(win.update_status, "faint", wrap=True)
        v.addWidget(self.update_status)
        self.refresh()

    def refresh(self):
        w = self.win
        self.info["database"].setText(breakable(w.db_summary()))
        self.info["settings"].setText(breakable(w.settings_folder()))
        self.info["display"].setText(w.display_summary())


# ---- picker for several databases ----------------------------------------------------------------------------
class DatabasePicker(QWidget):
    """Drawn inside the window over a dimmed backdrop: the databases a folder search found, newest first."""

    def __init__(self, win, found, folder: str, done):
        super().__init__(win)
        self.win, self.found, self._done = win, list(found), done
        k = min(manager().base_px / 14, 2.5)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(round(24 * k), round(24 * k), round(24 * k), round(24 * k))
        self.panel = GlassPanel("panel", 18)
        outer.addWidget(self.panel)
        v = QVBoxLayout(self.panel)
        v.setContentsMargins(round(24 * k), round(20 * k), round(24 * k), round(18 * k))
        v.setSpacing(px(8))
        v.addWidget(label("Pick a database", "h2"))
        v.addWidget(label(breakable(f"I found {len(self.found)} Chroma databases in {folder}"), "dim", wrap=True))
        self.list = QListWidget()
        self.list.setAccessibleName("Databases found")
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setStyleSheet(f"QListWidget {{ background: transparent; border: none; outline: 0; }}"
                                f"QListWidget::item {{ padding: {px(8)}px; border-radius: 8px; }}"
                                f"QListWidget::item:selected {{ background: {manager().theme.select_bg}; "
                                f"color: {manager().theme.text}; }}")
        for f in self.found:
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(f.mtime)) if f.mtime else "unknown"
            it = QListWidgetItem(f"{breakable(f.path)}\n{f.collections_label}  ·  last modified {when}")
            it.setToolTip(f.path)
            self.list.addItem(it)
        self.list.setCurrentRow(0)
        self.list.itemDoubleClicked.connect(lambda _it: self.accept())
        v.addWidget(self.list, 1)
        row = FlowLayout(spacing=px(10))
        self.cancel_btn = button("Cancel")
        self.open_btn = button("Open", "primary")
        for b in (self.cancel_btn, self.open_btn):
            b.keep_full_text = True
            row.addWidget(b)
        self.cancel_btn.clicked.connect(self.reject)
        self.open_btn.clicked.connect(self.accept)
        v.addLayout(row)
        self.setGeometry(win.rect())
        self.setFocusPolicy(Qt.StrongFocus)

    def _finish(self, choice):
        self.hide()
        self.deleteLater()
        if self.win.picker is self:
            self.win.picker = None
        self._done(choice)

    def accept(self):
        r = self.list.currentRow()
        self._finish(self.found[r] if 0 <= r < len(self.found) else None)

    def reject(self):
        self._finish(None)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.reject()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.accept()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), css_color(manager().theme.scrim))
        p.end()
