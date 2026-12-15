"""TekSQL's main window: the glass shell with the search page, Settings and About, and every action.

All app state (the open database, the search, filters, the selected result, settings) lives here, never only in
widgets, because a look change rebuilds every widget (see the glass kit's GlassShell). on_built() redraws the
screens from this state."""
from __future__ import annotations

import os
import re
import sqlite3
import sys
import threading
import time
from dataclasses import dataclass

from PySide6.QtCore import QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu

from .. import APP_NAME, APP_VERSION, URL_GITHUB, URL_OVERSEER, config, updates
from ..describe import describe, details_text, ordered_fields
from ..live_search import LiveSearch
from ..oracle_db import (DB_NAME, FRIENDLY, Filter, MultipleDatabasesError, OracleDB, OracleDbError, SearchPage as Page,
                         highlight_spans, scan_for_chroma)
from ..settings import Settings
from . import settings_pages
from .pages import COMPACT, FIND_LONG, FIND_SHORT, MODE_LABELS, ORDER_LABELS, ORDER_SHORT, title_roles, AboutPage, DatabasePicker, FilterRow, SearchPage, result_html
from .parts import esc, marked, solid
from .theme import fonts
from .theme.layout import px
from .theme.manager import manager
from .theme.settings_kit import PreviewText
from .theme.shell import SETTINGS, GlassShell, NavItem

ALL_LABEL = "All collections"
EMPTY_HELP = ("“Open database…” lets you choose the file yourself (usually named chroma.sqlite3). "
              "“Find database in folder…” looks through a folder you pick, and the folders inside it, and opens the "
              "Chroma database it finds. TekSQL only ever reads: it cannot change your database.")


def asset_path(*parts: str) -> str:
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, "assets", *parts)


@dataclass
class FilterState:
    key: str = ""
    op: str = "is"
    value: str = ""


class TekSQLWindow(GlassShell):
    URL_GITHUB = URL_GITHUB
    URL_OVERSEER = URL_OVERSEER
    _update_done = Signal(object, bool)
    _live_done = Signal(int, object, object, float, object)
    _scan_progress = Signal(int, object)
    _scan_done = Signal(int, object, object, bool)

    def __init__(self, settings: Settings | None = None, autoload: bool = True, startup_checks: bool = True):
        icon = asset_path("icon.png")
        super().__init__(APP_NAME, APP_VERSION, glyph="search", start_page="search", defer_build=True,
                         logo_path=icon if os.path.isfile(icon) else None, split_prefix="Tek")
        self.settings = settings or Settings.load()
        self.db: OracleDB | None = None
        self.result: Page | None = None
        self.sel: int | None = None
        self.terms: list[str] = []
        self.query = ""
        self.collection: str | None = None
        self.mode = "all"
        self.order = "best"
        self.filters: list[FilterState] = []
        self.coll_labels: list[tuple[str, str | None]] = [(ALL_LABEL, None)]
        self.banner = ""
        self.status_msg = "Ready"
        self.update_status = ""
        self.update_result: updates.UpdateResult | None = None
        self.copied_note = ""
        self.picker: DatabasePicker | None = None
        self.compact = False                 # narrow page or huge text: short labels (see SearchPage._relayout)
        self.live = LiveSearch(enabled=self.settings.live_search)
        self._busy = 0                       # background jobs running (live searches, folder scans, update check)
        self._scan_token = 0
        self._scan_cancel: threading.Event | None = None
        self._live_timer = QTimer(self, singleShot=True, timeout=self._live_fire)
        self._copy_timer = QTimer(self, singleShot=True, interval=2500, timeout=lambda: self._set_copied(""))
        self._update_done.connect(self._on_update_result)
        self._live_done.connect(self._on_live_done)
        self._scan_progress.connect(self._on_scan_progress)
        self._scan_done.connect(self._on_scan_done)
        for keys, slot in (("Ctrl+O", self.open_database), ("Ctrl+F", self.focus_search),
                           ("F1", lambda: self.navigate("about"))):
            QShortcut(QKeySequence(keys), self, activated=slot)
        self.build()
        self._place_window()
        if autoload:
            QTimer.singleShot(0, self.auto_open)
        if startup_checks and self.settings.check_updates_on_startup:
            QTimer.singleShot(1500, lambda: self.check_updates(manual=False))

    # ---- glass shell hooks --------------------------------------------------------------
    def nav_items(self):
        return [NavItem("search", "search", "Search", lambda: SearchPage(self)),
                NavItem(SETTINGS, "settings", "Settings", None, bottom=True),
                NavItem("about", "info", "About", lambda: AboutPage(self), bottom=True)]

    def settings_sections(self):
        return settings_pages.sections(self)

    def preview_text(self):
        return PreviewText(title="The Lantern Keeper's Almanac", subtitle="Oracle corpus · chunk 2 of 4",
                           chip="Read-only", button="Search")

    @property
    def page(self) -> SearchPage:
        return self.pages["search"]

    def on_built(self):
        tb = getattr(self, "titlebar", None)
        if tb is not None and hasattr(tb.title, "first_role"):
            tb.title.first_role, tb.title.second_role = title_roles()
            tb.title._refresh()
        if self.picker is not None:          # the picker was a child of the old widgets' window; keep it on top
            self.picker.setGeometry(self.rect())
            self.picker.raise_()
        self.refresh_all()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.picker is not None:
            self.picker.setGeometry(self.rect())

    # ---- painting the screens from state ------------------------------------------------------
    def refresh_all(self):
        p = self.page
        self.set_compact(p.width() < px(COMPACT) if p.width() > 0 else self.compact)
        p.q.setText(self.query)
        self._paint_db()
        self._paint_options()
        self._rebuild_filter_rows()
        self._paint_results()
        self.show_detail()
        self._paint_status()
        self._paint_update()
        self._set_copied(self.copied_note)
        about = self.pages.get("about")
        if about is not None:
            about.refresh()

    def _paint_db(self):
        p = self.page
        if self.db is None:
            p.chip.setText("No database open")
            p.chip.setProperty("chip", "dim")
            p.path.setText("Use “Open database…” or “Find database in folder…”")
            p.snapshot_note.hide()
        else:
            p.chip.setProperty("chip", "warn" if self.db.maybe_stale else "accent")
            p.chip.setText("Read-only snapshot" if self.db.maybe_stale else f"Read-only  ·  {self.db.total_count:,} chunks")
            p.path.setText(self.db.path)
            p.snapshot_note.setText("The file was in use by another program, so this is a frozen snapshot: the very "
                                    "latest changes may not show. Close the other program and reopen to see them.")
            p.snapshot_note.setVisible(self.db.maybe_stale)
        p.chip.style().unpolish(p.chip)
        p.chip.style().polish(p.chip)
        has = self.db is not None
        for w in (p.card,):
            w.setEnabled(has)

    def set_compact(self, on: bool, page=None):
        """Short forms of the long labels, so they fit whole instead of being cut. Long ones are in tooltips."""
        self.compact = on
        p = page or self.page
        for b in (p.btn_find, p.empty.find):
            b.setLabel(FIND_SHORT if on else FIND_LONG)
            b.updateGeometry()
        if self.pages.get("search") is p:
            self._refresh_collections()
            self._paint_options()

    def _paint_options(self):
        p = self.page
        p.order.blockSignals(True)
        p.order.clear()
        p.order.addItems(list((ORDER_SHORT if self.compact else ORDER_LABELS).values()))
        p.order.blockSignals(False)
        p.coll.blockSignals(True)
        p.coll.clear()
        p.coll.addItems([lbl for lbl, _ in self.coll_labels])
        idx = next((i for i, (_l, n) in enumerate(self.coll_labels) if n == self.collection), 0)
        p.coll.setCurrentIndex(idx)
        p.coll.blockSignals(False)
        p.coll.updateGeometry()          # signals were blocked, so the fitted width must be asked for again
        p.mode.setCurrentIndex(list(MODE_LABELS).index(self.mode))
        p.order.setCurrentIndex(list(ORDER_LABELS).index(self.order))
        p.order.updateGeometry()
        p.coll.setToolTip(next((self._long_label(n) for _l, n in self.coll_labels if n == self.collection), ""))

    def _rebuild_filter_rows(self):
        p = self.page
        while p.filters_box.count():
            w = p.filters_box.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        p.filter_rows = []
        if self.db is None:
            return
        names = [k for k, _ in self.db.fields(self.collection)]
        for i in range(len(self.filters)):
            row = FilterRow(self, i, names)
            p.filters_box.addWidget(row)
            p.filter_rows.append(row)
        p.filters_holder.setVisible(bool(self.filters))

    def _paint_results(self):
        p = self.page
        page = self.result
        if self.db is None:
            p.empty.show_text("Pick a Chroma database to begin", self.banner or EMPTY_HELP, True)
            p.results_stack.setCurrentWidget(p.empty)
            p.results.fill([])
            p.pager_label.setText("")
            p.btn_prev.setEnabled(False)
            p.btn_next.setEnabled(False)
            return
        if page is None or not page.hits:
            filters = bool(self.active_filters())
            if page is not None and (page.terms or filters):
                p.empty.show_text("No matches", "Try fewer words, a shorter part of a word, “any word” instead of "
                                  "“all words”" + (", or loosen a filter." if filters else "."), False)
            else:
                p.empty.show_text("Nothing to show", "This collection has nothing in it yet.", False)
            p.results_stack.setCurrentWidget(p.empty)
            p.results.fill([])
            p.pager_label.setText("0 results" if page is not None else "")
            p.btn_prev.setEnabled(False)
            p.btn_next.setEnabled(False)
            return
        p.results.fill([result_html(page.offset + i + 1, h, page.terms) for i, h in enumerate(page.hits)])
        p.results_stack.setCurrentWidget(p.results)
        p.pager_label.setText(f"{page.first:,}–{page.last:,} of {page.total:,}")
        p.btn_prev.setEnabled(page.has_prev)
        p.btn_next.setEnabled(page.has_next)
        if self.sel is not None and 0 <= self.sel < len(page.hits):
            p.results.blockSignals(True)
            p.results.setCurrentRow(self.sel)
            p.results.blockSignals(False)

    def _paint_status(self):
        self.page.status.setText(self.status_msg)

    def _paint_update(self):
        r = self.update_result
        b = self.page.btn_update
        if r and r.update_available:
            b.setText(f"Update available: {r.latest.lstrip('vV')}  ·  open release page")
            b.show()
        else:
            b.hide()

    def _set_copied(self, text: str):
        self.copied_note = text
        try:
            self.page.copied.setText(text)
            self.page.copied.setVisible(bool(text))
        except (KeyError, RuntimeError):
            pass

    # ---- opening databases ----------------------------------------------------------------
    def auto_open(self):
        """On start: reopen the last database if the setting is on; otherwise show the welcome."""
        path = self.settings.database_path
        if self.settings.open_last_on_start and path and self.db is None:
            if os.path.exists(path):
                self.load_path(path, user=False)
            else:
                self.banner = f"The database I opened last time isn't there any more:\n{path}\n\n" + EMPTY_HELP
                self._paint_results()

    def _start_dir(self) -> str:
        s = self.settings
        d = os.path.dirname(s.database_path) if s.database_path else s.last_folder
        return d if d and os.path.isdir(d) else ""

    def _ask_open_path(self) -> str:
        path, _ = QFileDialog.getOpenFileName(self, "Open a Chroma database (chroma.sqlite3)", self._start_dir(),
                                              f"Chroma database ({DB_NAME});;SQLite files (*.sqlite3 *.sqlite *.db);;"
                                              "All files (*)")
        return path

    def _ask_folder(self) -> str:
        start = self.settings.last_folder or self._start_dir()
        return QFileDialog.getExistingDirectory(self, "Pick a folder to search for Chroma databases",
                                                start if start and os.path.isdir(start) else "")

    def open_database(self):
        path = self._ask_open_path()
        if path:
            self.load_path(path, user=True)

    def find_database_in_folder(self):
        folder = self._ask_folder()
        if not folder:
            return
        self.settings.last_folder = folder
        self._save_settings()
        self.start_folder_scan(folder)

    def start_folder_scan(self, folder: str):
        """Walk `folder` in a background thread, then open / let you pick / explain. Cancellable."""
        if self._scan_cancel is not None:
            self._scan_cancel.set()
        cancel = threading.Event()
        self._scan_cancel = cancel
        self._scan_token += 1
        token = self._scan_token
        self.show_message("Looking for databases",
                          f"Looking for Chroma databases in:\n{folder}\n\nStarting…",
                          [("Cancel", None, cancel.set)], on_dismiss=cancel.set)
        self._busy += 1

        def work():
            try:
                found = scan_for_chroma(folder, cancel=cancel,
                                        on_progress=lambda d, f, cur, n: self._scan_progress.emit(token, (d, f, cur, n, folder)))
                self._scan_done.emit(token, (folder, found), None, cancel.is_set())
            except Exception as exc:  # noqa: BLE001  (shown to the user in plain words)
                self._scan_done.emit(token, (folder, []), exc, cancel.is_set())
        threading.Thread(target=work, daemon=True).start()

    def _on_scan_progress(self, token, status):
        if token != self._scan_token or self.message is None:
            return
        dirs, files, current, found, folder = status
        self.message.body.setText(f"Looking for Chroma databases in:\n{folder}\n\nLooked in {dirs:,} folders, checked "
                                  f"{files:,} database files, found {found}.\n{current}")

    def _on_scan_done(self, token, result, error, cancelled):
        self._busy -= 1
        if token != self._scan_token:
            return
        self._scan_cancel = None
        folder, found = result
        self.hide_message()
        if error is not None:
            self.show_message("Couldn't search that folder", str(error))
            return
        if cancelled:
            self.status_msg = "Folder search cancelled"
            self._paint_status()
            return
        if not found:
            self.show_message("Couldn't find a database",
                              f"I looked inside this folder and didn't find a Chroma database:\n{folder}\n\n"
                              "Use “Open database…” to pick the .sqlite3 file yourself, or try a folder closer to "
                              "where it lives.")
            return
        if len(found) == 1:
            self.load_path(found[0].path, user=True)
            return
        self.pick_database(found, folder, lambda choice: self.load_path(choice.path, user=True) if choice else None)

    def pick_database(self, found, folder: str, done):
        if self.picker is not None:
            self.picker.reject()
        self.picker = DatabasePicker(self, found, folder, done)
        self.picker.show()
        self.picker.raise_()
        self.picker.list.setFocus()
        return self.picker

    def recent_menu(self, anchor=None):
        recents = [p for p in self.settings.recent_databases if p]
        if not recents:
            self.show_message("Recent databases", "No databases opened yet. Use “Open database…” or "
                              "“Find database in folder…” first.")
            return None
        menu = QMenu(self)
        for path in recents:
            text = path if len(path) < 80 else "…" + path[-76:]
            act = menu.addAction(text)
            act.setToolTip(path)
            act.triggered.connect(lambda _=False, p=path: self.load_path(p, user=True))
        self._recent_menu = menu
        if anchor is not None:
            menu.popup(anchor.mapToGlobal(anchor.rect().bottomLeft()))
        return menu

    def load_path(self, path: str, user: bool = True) -> bool:
        """Open `path` read-only and show it. Returns True on success. Problems become a plain-English message."""
        try:
            db = OracleDB.open(path)
        except MultipleDatabasesError as exc:
            if user:
                self.pick_database(exc.found, exc.folder,
                                   lambda choice: self.load_path(choice.path, user=True) if choice else None)
            self.banner = str(exc)
            self.status_msg = "Pick one of the databases I found"
            self._paint_status()
            if self.db is None:
                self._paint_results()
            return False
        except OracleDbError as exc:
            return self._open_failed(str(exc), user)
        except (sqlite3.Error, OSError) as exc:      # anything unexpected still gets a readable message
            return self._open_failed(f"Something went wrong opening the database:\n{path}\n\n{exc}", user)
        if self.db is not None:
            self.db.close()
        self.db = db
        self.banner = ""
        self.settings.remember_database(db.path)
        self._save_settings()
        self.collection = None
        self.filters.clear()
        self.result, self.sel = None, None
        self._refresh_collections()
        self._paint_db()
        self._paint_options()
        self._rebuild_filter_rows()
        about = self.pages.get("about")
        if about is not None:
            about.refresh()
        self.run_search()
        return True

    def _open_failed(self, text: str, user: bool) -> bool:
        self.banner = text
        self.status_msg = "Couldn't open the database"
        self._paint_status()
        if self.db is None:
            self._paint_results()
        if user:
            self.show_message("Can't open this database", text)
        return False

    # ---- collections and filters ------------------------------------------------------------
    def _long_label(self, name: str | None) -> str:
        if self.db is None:
            return ALL_LABEL
        if name is None:
            return f"{ALL_LABEL} ({self.db.total_count:,})"
        c = self.db.collection(name)
        return f"{c.label} ({c.count:,})" if c else name

    def _refresh_collections(self):
        self.coll_labels = [(ALL_LABEL, None)]
        if self.db is not None:
            cols = sorted(self.db.collections, key=lambda c: (c.name != "akashic_records", c.name))
            if self.compact:      # friendly name only, no counts (the total is on the Read-only chip)
                self.coll_labels = [("All", None)] + [(FRIENDLY.get(c.name, c.name), c.name) for c in cols]
            else:
                self.coll_labels = [(self._long_label(None), None)] + [(self._long_label(c.name), c.name) for c in cols]
        if self.collection not in [n for _l, n in self.coll_labels]:
            self.collection = None

    def set_collection(self, name: str | None):
        self.collection = name
        if self.db is not None:
            names = [k for k, _ in self.db.fields(name)]
            for f in self.filters:
                if f.key and f.key not in names:
                    f.key, f.value = "", ""
        self._rebuild_filter_rows()
        self.run_search()

    def set_mode(self, mode: str):
        self.mode = mode
        self.run_search()

    def set_order(self, order: str):
        self.order = order
        self.run_search()

    def add_filter(self):
        if self.db is None:
            return
        self.filters.append(FilterState())
        self._rebuild_filter_rows()

    def remove_filter(self, i: int):
        if 0 <= i < len(self.filters):
            del self.filters[i]
        QTimer.singleShot(0, self._rebuild_filter_rows)     # the button that asked is inside the row
        self.run_search()

    def set_filter(self, i: int, key=None, op=None, value=None, typed: bool = False):
        if not (0 <= i < len(self.filters)):
            return
        f = self.filters[i]
        if key is not None and key != f.key:
            f.key, f.value = key, ""
            if key and self.db is not None:
                _vals, distinct = self.db.field_values(key, self.collection)
                f.op = "is" if distinct <= 40 else "contains"
            QTimer.singleShot(0, self._rebuild_filter_rows)
        if op is not None:
            f.op = op
        if value is not None:
            f.value = value
        if typed:
            self.query_typed(self.query)
        else:
            self.run_search()

    def active_filters(self) -> list[Filter]:
        return [Filter(f.key, f.value.strip(), f.op) for f in self.filters if f.key and f.value.strip()]

    # ---- searching ------------------------------------------------------------------------
    def focus_search(self):
        self.navigate("search")
        self.page.q.setFocus()
        self.page.q.selectAll()

    def query_typed(self, text: str):
        """A keystroke in the search box: maybe run a live search after a short pause."""
        self.query = text
        token, schedule = self.live.poke(text)
        if schedule and self.db is not None:
            self._live_token = token
            self._live_timer.start(self.live.delay_ms)
        else:
            self._live_timer.stop()

    def _live_fire(self):
        """Run the live search off the screen thread (with its own read-only connection); ignore it if a newer
        search has started meanwhile."""
        if self.db is None or not self.live.token_is_current(getattr(self, "_live_token", -1)):
            return
        path, expected = self.db.path, self.db
        seq = self.live.begin()
        args = (self.query, self.collection, self.active_filters(), self.mode, self.order, 0, self.settings.page_size)
        self._busy += 1

        def work():
            t0 = time.perf_counter()
            page, err = None, None
            try:
                local = OracleDB.open(path)
                try:
                    page = local.search(*args)
                finally:
                    local.close()
            except (sqlite3.Error, OSError, OracleDbError) as exc:
                err = exc
            self._live_done.emit(seq, page, err, (time.perf_counter() - t0) * 1000, expected)
        threading.Thread(target=work, daemon=True).start()

    def _on_live_done(self, seq, page, err, ms, expected):
        self._busy -= 1
        if not self.live.is_current(seq) or self.db is not expected:
            return
        if err is not None:
            self.status_msg = f"The search failed: {err}"
            self._paint_status()
            return
        self._apply_search(page, ms)

    def clear_search(self):
        self.query = ""
        self.page.q.setText("")
        self.filters.clear()
        self._rebuild_filter_rows()
        self.run_search()

    def run_search(self, offset: int = 0):
        if self.db is None:
            return
        self.query = self.page.q.text()
        self._live_timer.stop()
        seq = self.live.begin()       # also cancels a pending live search
        t0 = time.perf_counter()
        try:
            page = self.db.search(self.query, self.collection, self.active_filters(), self.mode, self.order, offset,
                                  self.settings.page_size)
        except sqlite3.Error as exc:
            self.status_msg = f"The search failed: {exc}"
            self._paint_status()
            return
        if self.live.is_current(seq):
            self._apply_search(page, (time.perf_counter() - t0) * 1000)

    def _apply_search(self, page, ms: float):
        self.result, self.terms, self.sel = page, page.terms, (0 if page.hits else None)
        self._paint_results()
        self.show_detail()
        coll = self.collection
        where = FRIENDLY.get(coll, coll) if coll else "all collections"
        filters = bool(self.active_filters())
        what = f"for “{self.query.strip()}”" if page.terms else ("with these filters" if filters else "")
        verb = "match" if (page.terms or filters) else "chunk"
        plural = "" if page.total == 1 else ("es" if verb == "match" else "s")
        self.status_msg = (f"{page.total:,} {verb}{plural} in {where} {what}".rstrip() + f"  ·  {ms:.0f} ms"
                           + (f"  ·  {page.note}" if page.note else ""))
        self._paint_status()

    def go_page(self, delta: int):
        page = self.result
        if page is None:
            return
        if delta > 0 and page.has_next:
            self.run_search(page.offset + page.limit)
        elif delta < 0 and page.has_prev:
            self.run_search(max(0, page.offset - page.limit))

    # ---- the selected result ------------------------------------------------------------------
    def current_hit(self):
        if self.result and self.sel is not None and 0 <= self.sel < len(self.result.hits):
            return self.result.hits[self.sel]
        return None

    def select(self, i: int):
        if not self.result or not (0 <= i < len(self.result.hits)):
            return
        self.sel = i
        lst = self.page.results
        if lst.currentRow() != i:
            lst.blockSignals(True)
            lst.setCurrentRow(i)
            lst.blockSignals(False)
        self.show_detail()

    def show_detail(self):
        p = self.page
        t = manager().theme
        hit = self.current_hit()
        font = (f"font-family:'{fonts.mono_family()}';" if self.settings.monospace_body else "")
        if hit is None:
            p.passage.setHtml(f'<div style="color:{solid(t.text_dim)};">Select a result to read the whole chunk here.</div>')
            p.fields.setHtml("")
        else:
            info = describe(hit)
            text = hit.document.strip()
            body = marked(text, highlight_spans(text, self.terms)) if text else "(this chunk has no text)"
            p.passage.setHtml(
                f'<div style="color:{solid(t.action)}; font-size:large; font-weight:600;">{esc(info.title)}</div>'
                f'<div style="color:{solid(t.text_dim)}; margin-bottom:8px;">{esc(info.subtitle)}</div>'
                f'<div style="white-space:pre-wrap; {font}">{body}</div>')
            rows = [("collection", hit.collection), ("chroma id", hit.embedding_id)] + ordered_fields(hit.metadata)
            cells = "".join(f'<tr><td style="color:{solid(t.text_dim)}; padding-right:14px;">{esc(k)}</td>'
                            f'<td>{esc(v)}</td></tr>' for k, v in rows)
            p.fields.setHtml(f'<div style="color:{solid(t.text_faint)}; font-weight:600;">ALL FIELDS</div>'
                             f'<table cellspacing="2">{cells}</table>')
        has = hit is not None
        p.btn_copy_text.setEnabled(has)
        p.btn_copy_all.setEnabled(has)
        p.btn_copy_path.setEnabled(has and bool(describe(hit).path))
        if p.mono.isChecked() != self.settings.monospace_body:
            p.mono.blockSignals(True)
            p.mono.setChecked(self.settings.monospace_body)
            p.mono.blockSignals(False)

    def set_monospace(self, on: bool):
        self.update_setting(monospace_body=bool(on))

    def _copy(self, text: str, what: str):
        QGuiApplication.clipboard().setText(text)
        self._set_copied(f"Copied {what}")
        self._copy_timer.start()

    def copy_text(self):
        hit = self.current_hit()
        if hit:
            self._copy(hit.document, "the text")

    def copy_details(self):
        hit = self.current_hit()
        if hit:
            self._copy(details_text(hit), "text and details")

    def copy_path(self):
        hit = self.current_hit()
        if hit and describe(hit).path:
            self._copy(describe(hit).path, "the file path")

    # ---- facts for About ----------------------------------------------------------------------
    def db_summary(self) -> str:
        if self.db is None:
            return "none open"
        mode = "read-only snapshot (file was in use)" if self.db.maybe_stale else "read-only"
        counts = ", ".join(f"{c.name} {c.count:,}" for c in self.db.collections)
        return f"{self.db.path}  ({mode}; {counts})"

    def settings_folder(self) -> str:
        return config.config_dir()

    def display_summary(self) -> str:
        scr = self.screen() or QGuiApplication.primaryScreen()
        ap = manager().appearance
        scale = "Auto" if not ap.ui_scale else f"{ap.ui_scale}%"
        if scr is None:
            return f"UI scale {scale}, text {ap.font_size} pt"
        g = scr.geometry()
        dpr = scr.devicePixelRatio()
        return (f"Screen {round(g.width() * dpr)}×{round(g.height() * dpr)} at {dpr * 100:.0f}% Windows scaling, "
                f"UI scale {scale}, text {ap.font_size} pt")

    def copy_about_details(self):
        from PySide6 import __version__ as pyside_version
        text = "\n".join([f"{APP_NAME} {APP_VERSION}", f"Database: {self.db_summary()}",
                          f"Settings folder: {self.settings_folder()}", f"Display: {self.display_summary()}",
                          f"Python {sys.version.split()[0]}, PySide6 {pyside_version}, SQLite {sqlite3.sqlite_version}"])
        self._copy(text, "the details")
        self.show_toast("Copied", "TekSQL's version, database and display details are on the clipboard.",
                        [("OK", "primary", None)])

    # ---- settings, links, updates -------------------------------------------------------------
    def update_setting(self, **changes):
        for k, v in changes.items():
            setattr(self.settings, k, v)
        self._save_settings()
        if "live_search" in changes:
            self.live.enabled = bool(self.settings.live_search)
        if "monospace_body" in changes:
            self.show_detail()
        if "page_size" in changes and self.db is not None:
            self.run_search()

    def _save_settings(self):
        try:
            self.settings.save()
        except OSError:
            pass

    def clear_recent(self):
        self.settings.recent_databases = []
        self._save_settings()
        self.rebuild()

    def change_database(self):
        """Settings → Database file → Change…: opens the new file at once (read-only)."""
        path = self._ask_open_path()
        if path and self.load_path(path, user=True):
            self.rebuild()

    def open_link(self, url: str):
        QDesktopServices.openUrl(QUrl(url))

    def open_release_page(self):
        if self.update_result and self.update_result.update_available:
            self.open_link(self.update_result.url)

    def check_updates(self, manual: bool = True):
        self._set_update_status("Checking GitHub for a newer TekSQL…")
        self._busy += 1

        def work():
            self._update_done.emit(updates.check_latest(), manual)
        threading.Thread(target=work, daemon=True).start()

    def _on_update_result(self, res, manual: bool):
        self._busy -= 1
        self.update_result = res
        self._set_update_status(res.message)
        self._paint_update()
        if res.update_available:
            self.show_toast("A newer TekSQL is out", res.message,
                            [("Later", "flat", None), ("Open the release page", "primary", lambda: self.open_link(res.url))])
        elif manual:
            self.show_toast("Check for updates", res.message, [("OK", "primary", None)])

    def _set_update_status(self, text: str):
        self.update_status = text
        about = self.pages.get("about")
        if about is not None:
            about.update_status.setText(text)
        lb = getattr(self, "w_update_status", None)
        try:
            if lb is not None:
                lb.setText(text)
        except RuntimeError:
            pass

    # ---- window --------------------------------------------------------------------------
    def _place_window(self):
        m = re.match(r"^(\d+)x(\d+)([+-]-?\d+)([+-]-?\d+)$", self.settings.window_geometry or "")
        if self.settings.remember_window and m:
            w, h, x, y = (int(v) for v in m.groups())
            screen = QGuiApplication.screenAt(self.geometry().center()) or QGuiApplication.primaryScreen()
            avail = screen.availableGeometry() if screen else None
            if avail is not None:
                w, h = min(w, avail.width()), min(h, avail.height())
                x = max(avail.left(), min(x, avail.right() - 200))
                y = max(avail.top(), min(y, avail.bottom() - 200))
            self.resize(max(w, self.minimumWidth()), max(h, self.minimumHeight()))
            self.move(x, y)

    def _remember_geometry(self):
        if self.settings.remember_window and not self.isMaximized():
            g = self.geometry()
            self.settings.window_geometry = f"{g.width()}x{g.height()}+{g.x()}+{g.y()}"
        self.settings.window_zoomed = self.isMaximized()

    def closeEvent(self, event):
        if self._scan_cancel is not None:
            self._scan_cancel.set()
        self._live_timer.stop()
        if self.settings.remember_window:
            self._remember_geometry()
            self._save_settings()
        if self.db is not None:
            self.db.close()
            self.db = None
        super().closeEvent(event)

    # ---- for tests -------------------------------------------------------------------------
    def wait_idle(self, timeout: float = 20.0) -> bool:
        end = time.monotonic() + timeout
        app = QApplication.instance()
        while time.monotonic() < end:
            app.processEvents()
            if self._busy <= 0 and not self._live_timer.isActive():
                app.processEvents()
                return True
            time.sleep(0.005)
        return False
