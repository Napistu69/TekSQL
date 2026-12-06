"""GUI behaviour tests: opening, searching, filters, paging, copy, errors, Settings, About, scaling.

They need a display (Windows, or `xvfb-run -a` on Linux) and skip themselves without one. Config goes to a temp
file, never the user's own. Message boxes and file pickers are replaced so nothing blocks.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import tkinter as tk
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from oracle_viewer import scaling as _scaling_for_dpi  # noqa: E402
_scaling_for_dpi.make_dpi_aware()          # before the first Tk(), the same order as gui.main


def _display_ok() -> bool:
    try:
        r = tk.Tk()
        r.destroy()
        return True
    except tk.TclError:
        return False


HAVE_DISPLAY = _display_ok()

from make_fixture import build  # noqa: E402
from oracle_viewer import scaling  # noqa: E402
from oracle_viewer.settings import Settings  # noqa: E402

if HAVE_DISPLAY:
    from oracle_viewer.gui import App  # noqa: E402


def walk(widget):
    yield widget
    for c in widget.winfo_children():
        yield from walk(c)


def texts(widget):
    out = []
    for w in walk(widget):
        try:
            out.append(str(w.cget("text")))
        except tk.TclError:
            pass
    return out


def tagged(text_widget, tag):
    """The text covered by a tag in a Text widget."""
    ranges = text_widget.tag_ranges(tag)
    return [text_widget.get(ranges[i], ranges[i + 1]) for i in range(0, len(ranges), 2)]


@unittest.skipUnless(HAVE_DISPLAY, "no display (use xvfb-run -a)")
class GuiCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ov-gui-")
        cls.db_path = os.path.join(cls.tmp, "chroma.sqlite3")
        cls.facts = build(cls.db_path)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.cfg = os.path.join(tempfile.mkdtemp(prefix="ov-cfg-", dir=self.tmp), "config.json")
        self.env = mock.patch.dict(os.environ, {"TEKTRIBE_ORACLE_VIEWER_CONFIG": self.cfg})
        self.env.start()
        self.msgs = []
        for name in ("showwarning", "showinfo", "showerror"):
            p = mock.patch(f"tkinter.messagebox.{name}", side_effect=lambda *a, **k: self.msgs.append((a, k)))
            p.start()
            self.addCleanup(p.stop)
        self.root = tk.Tk()
        self.addCleanup(self._close)

    def _close(self):
        try:
            for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
                self.root.after_cancel(job)           # a pending callback must not outlive its window
            for w in list(self.root.winfo_children()):
                if isinstance(w, tk.Toplevel):
                    w.destroy()
            self.root.destroy()
        except tk.TclError:
            pass                      # already closed by the test itself
        self.env.stop()
        scaling.set_factor(1.0)

    def pump(self, ms=250):
        """Let scheduled callbacks (root.after) run."""
        end = time.time() + ms / 1000
        while time.time() < end:
            self.root.update()
            time.sleep(0.01)

    def make(self, **kw) -> "App":
        s = Settings()
        s.ui_scale = kw.pop("ui_scale", 100)
        s.remember_window = False
        for k, v in kw.items():
            setattr(s, k, v)
        app = App(self.root, s, autoload=False)
        self.root.update()
        return app

    def opened(self, **kw) -> "App":
        app = self.make(**kw)
        self.assertTrue(app.load_path(self.db_path, user=False))
        self.root.update()
        return app


class OpenAndSearchTests(GuiCase):
    def test_opens_and_shows_collections_with_counts(self):
        app = self.opened()
        labels = [l for l, _ in app.coll_labels]
        self.assertEqual(len(labels), 3)
        self.assertIn(f"({self.facts['total']})", labels[0])
        self.assertIn(f"akashic_records · Oracle corpus ({self.facts['akashic_records']})", labels)
        self.assertIn(f"agent_memory · Agent memory ({self.facts['agent_memory']})", labels)
        self.assertEqual(labels[1].split(" ")[0], "akashic_records")          # the Oracle corpus comes first
        pill = " ".join(str(app.pill.itemcget(i, "text")) for i in app.pill.find_all() if app.pill.type(i) == "text")
        self.assertIn("Read-only", pill)
        self.assertIn(f"{self.facts['total']} chunks", pill)
        self.assertEqual(app.page.total, self.facts["total"])
        self.assertIn(self.db_path, app.path_lbl.cget("text"))

    def test_search_shows_highlighted_excerpt_and_detail(self):
        app = self.opened()
        app.q_var.set("lantern")
        app.run_search()
        self.root.update()
        self.assertEqual(app.page.total, 3)
        marks = tagged(app.results, "hl")
        self.assertTrue(marks and all(m.lower() == "lantern" for m in marks), marks)
        self.assertIn("3 matches", app.status_lbl.cget("text"))
        # first result is selected and the whole chunk is in the detail pane, with the word highlighted
        self.assertEqual(app.sel, 0)
        self.assertIn(app.page.hits[0].document.strip(), app.detail.get("1.0", "end"))
        self.assertTrue(all(m.lower() == "lantern" for m in tagged(app.detail, "hl")))
        app.select(1)
        self.assertIn(app.page.hits[1].document.strip(), app.detail.get("1.0", "end"))
        self.assertIn("chroma id", app.meta.get("1.0", "end"))
        meta = app.meta.get("1.0", "end")
        for key in ("title", "file_name", "status", "chunk_index"):
            self.assertIn(key, meta)

    def test_enter_key_searches_and_clear_resets(self):
        app = self.opened()
        app.q_entry.focus_force()
        app.q_var.set("river")
        app.q_entry.event_generate("<Return>")
        self.root.update()
        self.assertLess(app.page.total, self.facts["total"])
        app.clear_search()
        self.assertEqual(app.page.total, self.facts["total"])

    def test_collection_picker_limits_results(self):
        app = self.opened()
        app.coll_var.set(next(l for l, n in app.coll_labels if n == "agent_memory"))
        app._on_collection()
        self.assertEqual(app.page.total, self.facts["agent_memory"])
        self.assertTrue(all(h.collection == "agent_memory" for h in app.page.hits))
        app.coll_var.set(next(l for l, n in app.coll_labels if n == "akashic_records"))
        app._on_collection()
        self.assertEqual(app.page.total, self.facts["akashic_records"])

    def test_no_match_message(self):
        app = self.opened()
        app.q_var.set("zzzxqv")
        app.run_search()
        self.assertIn("No matches", app.results.get("1.0", "end"))
        self.assertEqual(app.current_hit(), None)
        self.assertIn("Select a result", app.detail.get("1.0", "end"))

    def test_filter_from_the_screen(self):
        app = self.opened()
        app.coll_var.set(next(l for l, n in app.coll_labels if n == "akashic_records"))
        app._on_collection()
        app.add_filter()
        st = app.filter_state[0]
        row = app.filter_rows[0]
        self.assertIn("status", row["key"].cget("values"))
        self.assertNotIn("class", row["key"].cget("values"))          # a memory-only field is not offered here
        st["key"].set("status")
        row["key"].event_generate("<<ComboboxSelected>>")
        self.root.update()
        self.assertIn("stable", row["value"].cget("values"))
        st["value"].set("stable")
        row["value"].event_generate("<<ComboboxSelected>>")
        self.root.update()
        self.assertTrue(app.page.total and app.page.total < self.facts["akashic_records"])
        self.assertTrue(all(h.metadata["status"] == "stable" for h in app.page.hits))
        app.remove_filter(st)
        self.assertEqual(app.page.total, self.facts["akashic_records"])

    def test_paging_with_no_query(self):
        app = self.opened(page_size=25)
        self.assertEqual((len(app.page.hits), app.page.total), (25, self.facts["total"]))
        self.assertIn(f"1–25 of {self.facts['total']}", app.pager_lbl.cget("text"))
        app.go_page(1)
        remain = self.facts["total"] - 25
        self.assertEqual((len(app.page.hits), app.page.first, app.page.last), (remain, 26, 25 + remain))
        self.assertIn(f"26–{25 + remain} of {self.facts['total']}", app.pager_lbl.cget("text"))
        first_id = app.page.hits[0].row_id
        app.go_page(1)                                   # no next page: nothing happens
        self.assertEqual(app.page.hits[0].row_id, first_id)
        app.go_page(-1)
        self.assertEqual(app.page.first, 1)

    def test_clicking_a_result_selects_it_and_arrow_keys_move(self):
        app = self.opened()
        app.q_var.set("lantern")
        app.run_search()
        self.root.update()
        line = app._hit_starts[1]
        bbox = None
        app.results.see(f"{line}.0")
        self.root.update()
        bbox = app.results.bbox(f"{line}.2")
        self.assertIsNotNone(bbox)
        # After an earlier test has destroyed its window, Windows may not focus the new one by itself.
        # Generated key events only reach the widget once it actually has focus.
        self.root.lift()
        self.root.focus_force()
        app.results.focus_set()
        self.root.update()
        app.results.event_generate("<Button-1>", x=bbox[0] + 2, y=bbox[1] + 2)
        self.pump(80)
        self.assertEqual(app.sel, 1)
        app.results.focus_set()
        app.results.event_generate("<Down>")
        self.pump(80)
        self.assertEqual(app.sel, 2)
        app.results.event_generate("<Down>")
        self.pump(80)
        self.assertEqual(app.sel, 2)
        app.results.event_generate("<Up>")
        self.pump(80)
        self.assertEqual(app.sel, 1)

    def test_copy_buttons(self):
        app = self.opened()
        app.q_var.set("lantern")
        app.run_search()
        hit = app.current_hit()
        app.copy_text()
        self.assertEqual(self.root.clipboard_get(), hit.document)
        app.copy_details()
        text = self.root.clipboard_get()
        self.assertIn(hit.document.strip(), text)
        self.assertIn("collection: ", text)
        app.select(next(i for i, h in enumerate(app.page.hits) if h.collection == "akashic_records"))
        app.copy_path()
        self.assertTrue(self.root.clipboard_get().endswith(".md"))

    def test_database_stays_byte_identical_after_a_session(self):
        from test_db import snapshot
        before = snapshot(self.db_path)
        app = self.opened()
        app.q_var.set("river")
        app.run_search()
        app.add_filter()
        app.clear_search()
        app.on_close()
        self.assertEqual(snapshot(self.db_path), before)


class ErrorTests(GuiCase):
    def test_missing_file_shows_friendly_message_and_app_survives(self):
        app = self.make()
        ok = app.load_path(os.path.join(self.tmp, "gone", "chroma.sqlite3"), user=True)
        self.assertFalse(ok)
        self.assertEqual(len(self.msgs), 1)
        title, body = self.msgs[0][0][0], self.msgs[0][0][1]
        self.assertIn("Can't open", title)
        self.assertIn("can't find that file", body)
        self.assertNotIn("Traceback", body)
        shown = app.results.get("1.0", "end")
        self.assertIn("can't find that file", shown)
        self.assertIn("Find database in folder", shown)
        self.assertTrue(app.load_path(self.db_path, user=False))       # and it recovers
        self.assertEqual(app.page.total, self.facts["total"])

    def test_not_a_chroma_file(self):
        bad = os.path.join(self.tmp, "readme.txt")
        with open(bad, "w") as fh:
            fh.write("just text")
        app = self.make()
        self.assertFalse(app.load_path(bad, user=True))
        self.assertIn("isn't a database file I understand", self.msgs[-1][0][1])

    def test_failed_open_keeps_the_previous_database(self):
        app = self.opened()
        self.assertFalse(app.load_path(os.path.join(self.tmp, "gone.sqlite3"), user=False))
        self.assertIs(app.db.path, app.db.path)
        self.assertEqual(app.db.total_count, self.facts["total"])
        self.assertEqual(app.settings.database_path, self.db_path)

    def pump_until(self, pred, timeout=6.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.root.update()
            if pred():
                return
            time.sleep(0.02)
        raise AssertionError("timed out waiting for folder scan")

    def test_find_folder_without_database(self):
        empty = os.path.join(self.tmp, "empty-library")
        os.makedirs(empty, exist_ok=True)
        app = self.make()
        with mock.patch("tkinter.filedialog.askdirectory", return_value=empty):
            app.find_database_in_folder()
        self.pump_until(lambda: app._scan_done)
        self.assertEqual(len(self.msgs), 1)
        self.assertIn("didn't find a Chroma database", self.msgs[0][0][1])
        self.assertIsNone(app.db)
        self.assertEqual(app.settings.last_folder, empty)

    def test_find_folder_opens_the_one_database(self):
        from oracle_viewer.oracle_db import STANDARD_REL
        root = os.path.join(self.tmp, "library")
        target = os.path.join(root, STANDARD_REL)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy(self.db_path, target)
        app = self.make()
        with mock.patch("tkinter.filedialog.askdirectory", return_value=root):
            app.find_database_in_folder()
        self.pump_until(lambda: app.db is not None)
        self.assertEqual(app.db.path, target)
        self.assertEqual(app.settings.last_folder, root)
        self.assertIn(target, app.settings.recent_databases)

    def test_file_picker(self):
        app = self.make()
        with mock.patch("tkinter.filedialog.askopenfilename", return_value=self.db_path):
            app.open_database()
        self.assertEqual(app.db.path, self.db_path)
        with mock.patch("tkinter.filedialog.askopenfilename", return_value=""):      # cancelled
            app.open_database()
        self.assertEqual(app.db.path, self.db_path)


class RememberTests(GuiCase):
    def test_last_path_is_remembered_and_reopened(self):
        app = self.opened()
        app.on_close()
        self.root = tk.Tk()
        s = Settings.load()
        self.assertEqual(s.database_path, self.db_path)
        s.ui_scale, s.remember_window = 100, False
        app2 = App(self.root, s)                       # autoload on
        self.pump()
        self.assertIsNotNone(app2.db)
        self.assertEqual(app2.db.path, self.db_path)
        self.assertEqual(app2.page.total, self.facts["total"])

    def test_missing_last_path_shows_message_not_crash(self):
        s = Settings()
        s.database_path, s.ui_scale, s.remember_window = os.path.join(self.tmp, "moved", "chroma.sqlite3"), 100, False
        app = App(self.root, s)
        self.pump()
        self.assertIsNone(app.db)
        self.assertIn("isn't there any more", app.results.get("1.0", "end"))


class SettingsAboutTests(GuiCase):
    def test_settings_dialog_applies_theme_and_keeps_search(self):
        app = self.opened()
        app.q_var.set("lantern")
        app.run_search()
        dlg = app.open_settings()
        self.root.update()
        self.assertTrue(any("Appearance".upper() in t.upper() for t in texts(dlg.win)))
        self.assertTrue(any("Results per page" in t for t in texts(dlg.win)))
        dlg.v_theme.set("Light (sage)")
        dlg.v_size.set("13")
        dlg.v_pagesize.set("100")
        dlg.ok()
        self.root.update()
        self.assertEqual(app.settings.theme, "light")
        self.assertEqual(app.settings.font_size, 13)
        saved = Settings.load()
        self.assertEqual((saved.theme, saved.font_size, saved.page_size), ("light", 13, 100))
        self.assertEqual(app.q_var.get(), "lantern")                    # nothing typed was lost
        self.assertIn("lantern", [m.lower() for m in tagged(app.results, "hl")])
        self.assertEqual(app.page.limit, 100)
        self.assertEqual(self.root.cget("bg").upper(), "#EEF3F0")

    def test_settings_cancel_changes_nothing(self):
        app = self.opened()
        dlg = app.open_settings()
        dlg.v_theme.set("Light (sage)")
        dlg.cancel()
        self.assertEqual(app.settings.theme, "emerald")

    def test_update_check_is_off_by_default_and_never_runs_unasked(self):
        with mock.patch("oracle_viewer.updates.check_latest") as chk:
            app = self.opened()
            self.pump(1700)                      # longer than the delay a startup check would use
            chk.assert_not_called()
        self.assertFalse(app.settings.check_updates_on_startup)

    def test_manual_update_check_reports_in_plain_words(self):
        from oracle_viewer import updates
        app = self.opened()
        res = updates.UpdateResult(updates.NO_RELEASES, "You're on the latest version (no releases published yet).", "0.1.0")
        app._on_update_result(res, manual=True)
        self.assertTrue(self.msgs and "latest version" in self.msgs[-1][0][1])

    def test_about_has_links_version_and_logo(self):
        from oracle_viewer import APP_VERSION, URL_GITHUB, URL_OVERSEER
        app = self.opened()
        about = app.open_about()
        self.root.update()
        t = texts(about.win)
        self.assertTrue(any(APP_VERSION in x for x in t))
        self.assertTrue(any("GitHub: Napistu69/TekTribe-Oracle-Viewer" in x for x in t))
        self.assertTrue(any(x == "overseer.ae" for x in t))
        links = [w.url for w in walk(about.win) if hasattr(w, "url")]
        self.assertIn(URL_GITHUB, links)
        self.assertIn(URL_OVERSEER, links)
        self.assertTrue(any(str(w.cget("image")) for w in walk(about.win) if w.winfo_class() == "Label" and str(w.cget("image"))))
        self.assertTrue(any("MIT" in x for x in t))
        self.assertTrue(any(self.db_path in x for x in t))
        self.assertTrue(any(w.winfo_class() == "Label" and str(w.cget("text")) == "Check for updates" for w in walk(about.win)))

    def test_main_window_has_footer_links(self):
        from oracle_viewer import URL_GITHUB, URL_OVERSEER
        app = self.make()
        links = [w.url for w in walk(app.shell) if hasattr(w, "url")]
        self.assertIn(URL_GITHUB, links)
        self.assertIn(URL_OVERSEER, links)



class UniversalOpenAndFeaturesTests(GuiCase):
    def pump_until(self, pred, timeout=6.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.root.update()
            if pred():
                return
            time.sleep(0.02)
        raise AssertionError("timed out")

    def test_welcome_has_generic_buttons_and_no_overseer_guesses(self):
        app = self.make()
        shown = app.results.get("1.0", "end")
        self.assertIn("Find database in folder", shown)
        self.assertIn("Open database", shown)
        self.assertNotIn("Overseer", shown)
        self.assertNotIn(r"C:\\TekTribe", shown)
        self.assertNotIn("Open Overseer", texts(app.shell))
        self.assertIn("Find database in folder…", texts(app.shell))

    def test_find_folder_several_databases_uses_the_picker(self):
        from oracle_viewer.oracle_db import FoundDb
        root = os.path.join(self.tmp, "many")
        a = os.path.join(root, "east", "chroma.sqlite3")
        b = os.path.join(root, "west", "memory.sqlite3")
        os.makedirs(os.path.dirname(a), exist_ok=True)
        os.makedirs(os.path.dirname(b), exist_ok=True)
        shutil.copy(self.db_path, a)
        shutil.copy(self.db_path, b)
        app = self.make()
        picked = {"called": False, "folder": None, "count": 0}

        def pick(found, folder):
            picked["called"] = True
            picked["folder"] = folder
            picked["count"] = len(found)
            paths = {os.path.abspath(f.path) for f in found}
            self.assertEqual(paths, {os.path.abspath(a), os.path.abspath(b)})
            for f in found:
                self.assertTrue(f.collections_label)
                self.assertIn("akashic_records", f.collections_label)
            # pick the second
            return found[1] if os.path.abspath(found[0].path) != os.path.abspath(b) else found[0]

        with mock.patch.object(app, "_pick_database", side_effect=pick):
            with mock.patch("tkinter.filedialog.askdirectory", return_value=root):
                app.find_database_in_folder()
            self.pump_until(lambda: app.db is not None)
        self.assertTrue(picked["called"])
        self.assertEqual(picked["count"], 2)
        self.assertEqual(os.path.abspath(app.db.path), os.path.abspath(b))

    def test_database_picker_lists_path_collections_and_mtime(self):
        from oracle_viewer.dialogs import DatabasePickerDialog
        from oracle_viewer.oracle_db import inspect_chroma
        a = inspect_chroma(self.db_path)
        b_path = os.path.join(self.tmp, "other.sqlite3")
        shutil.copy(self.db_path, b_path)
        os.utime(b_path, None)
        b = inspect_chroma(b_path)
        self.assertIsNotNone(a) and self.assertIsNotNone(b)
        dlg = DatabasePickerDialog(self.root, [a, b], self.tmp, wait=False)
        self.root.update()
        rows = [dlg.tree.item(iid, "values") for iid in dlg._iids]
        self.assertEqual(len(rows), 2)
        joined = " ".join(" ".join(map(str, row)) for row in rows)
        self.assertIn(self.db_path, joined)
        self.assertIn(b_path, joined)
        self.assertIn("akashic_records", joined)
        self.assertIn("agent_memory", joined)
        self.assertRegex(joined, r"\d{4}-\d{2}-\d{2}")
        dlg.tree.selection_set(dlg._iids[1])
        dlg.ok()
        self.assertEqual(dlg.choice.path, b.path)

    def test_recent_list_is_remembered_and_reopens(self):
        other = os.path.join(self.tmp, "second.sqlite3")
        shutil.copy(self.db_path, other)
        app = self.make()
        self.assertTrue(app.load_path(self.db_path, user=False))
        self.assertTrue(app.load_path(other, user=False))
        recents = app.settings.recent_databases
        self.assertEqual(recents[0], other)
        self.assertIn(self.db_path, recents)
        loaded = Settings.load()
        self.assertEqual(loaded.recent_databases[:2], [other, self.db_path])
        # Reopen the first one from the recent list
        self.assertTrue(app.load_path(recents[1], user=False))
        self.assertEqual(app.db.path, self.db_path)
        self.assertEqual(app.settings.recent_databases[0], self.db_path)

    def test_monospace_toggle_persists_and_applies_to_passage_text(self):
        app = self.opened()
        app.q_var.set("lattice")
        app.run_search()
        self.root.update()
        self.assertGreater(app.page.total, 0)
        app.sel = 0
        # show the diagram hit if present
        for i, hit in enumerate(app.page.hits):
            if "Gate" in (hit.document or "") or "lattice" in (hit.document or "").lower():
                app.sel = i
                break
        app.show_detail()
        self.root.update()
        self.assertFalse(app.settings.monospace_body)
        body_before = str(app.detail.tag_cget("body", "font"))
        app.v_mono.set(True)
        app.toggle_monospace()
        self.root.update()
        self.assertTrue(app.settings.monospace_body)
        body_after = str(app.detail.tag_cget("body", "font"))
        self.assertNotEqual(body_before, body_after)
        self.assertEqual(body_after, str(app.f_mono))
        # metadata stays proportional
        self.assertEqual(str(app.meta.tag_cget("val", "font")), str(app.f_small))
        loaded = Settings.load()
        self.assertTrue(loaded.monospace_body)
        # Reopen with the saved setting
        app2 = self.opened(monospace_body=True)
        self.assertTrue(app2.settings.monospace_body)
        app2.show_detail()
        self.root.update()
        self.assertEqual(str(app2.detail.tag_cget("body", "font")), str(app2.f_mono))

    def test_live_search_debounces_and_drops_stale_results(self):
        app = self.opened()
        app.live.delay_ms = 40
        # Too-short fragments must not search
        app.q_var.set("la")
        ev = type("E", (), {"keysym": "a"})()
        app._on_query_key(ev)
        self.root.update()
        time.sleep(0.1)
        self.root.update()
        self.assertEqual(app.page.total, self.facts["total"])  # still browsing
        # Coalesce rapid keystrokes: only the last query should remain
        applied = []
        orig = app._apply_search

        def wrap(page, ms):
            applied.append(" ".join(page.terms))
            return orig(page, ms)
        app._apply_search = wrap
        app.q_var.set("lan")
        app._on_query_key(ev)
        app.q_var.set("lant")
        app._on_query_key(ev)
        app.q_var.set("lantern")
        app._on_query_key(ev)
        deadline = time.time() + 3
        while time.time() < deadline:
            self.root.update()
            if app.page and app.page.terms and "lantern" in " ".join(app.page.terms):
                break
            time.sleep(0.03)
        self.root.update()
        self.assertEqual(app.page.total, 3)
        # Every applied live result should be for the latest query, never an older fragment
        self.assertTrue(applied)
        self.assertTrue(applied and all(q.strip().lower() == "lantern" for q in applied), applied)
        # A stale apply is ignored
        stale_seq = app.live.seq - 1 if app.live.seq else 0
        self.assertFalse(app.live.is_current(stale_seq))
        # Enter still searches even 1–2 letters
        app.q_var.set("lo")
        app.run_search()
        self.root.update()
        self.assertGreater(app.page.total, 0)
        # Turning live search off blocks as-you-type
        app.live.enabled = False
        before = app.page.total
        app.q_var.set("lantern")
        token, schedule = app.live.poke("lantern")
        self.assertFalse(schedule)

    def test_settings_has_monospace_live_search_and_recents(self):
        app = self.opened()
        app.settings.remember_database(self.db_path)
        app.settings.save()
        dlg = app.open_settings()
        self.root.update()
        t = texts(dlg.win)
        self.assertTrue(any("monospaced" in x.lower() or "Monospace" in x for x in t), t)
        self.assertTrue(any("Search as you type" in x for x in t), t)
        self.assertTrue(any("Recent databases" in x for x in t), t)
        self.assertTrue(any(self.db_path in x or self.db_path[-40:] in x or self.db_path in "".join(t) for x in t) or
                        any(self.db_path[-30:] in x for x in t), t)
        dlg.v_mono.set(True)
        dlg.v_live.set(False)
        dlg.ok()
        self.root.update()
        self.assertTrue(app.settings.monospace_body)
        self.assertFalse(app.settings.live_search)
        self.assertFalse(app.live.enabled)


class ScalingTests(GuiCase):
    def test_window_fits_work_area_at_every_scale(self):
        for pct in (100, 150, 200):
            app = self.opened(ui_scale=pct)
            self.root.update()
            self.assertAlmostEqual(app.factor, pct / 100.0)
            self.assertEqual(scaling.px(10), round(10 * pct / 100))
            wx, wy, ww, wh = scaling.work_area(self.root)
            fx, fy, fr, fb = scaling.frame_rect(self.root)
            self.assertGreaterEqual(fx, wx - 2)
            self.assertLessEqual(fr, wx + ww + 2)
            self.assertLessEqual(fb, wy + wh + 2)
            # the footer link row and the pager are still on screen
            self.assertLessEqual(app.status_lbl.winfo_rooty() + app.status_lbl.winfo_height(), self.root.winfo_rooty() + self.root.winfo_height() + 1)
            self.assertGreater(app.btn_next.winfo_width(), 1)
            self._close()
            self.setUp()

    def test_fonts_and_rows_grow_with_scale(self):
        a = self.opened(ui_scale=100)
        size100 = a.f_body.metrics("linespace")
        px100 = scaling.px(100)
        self._close()
        self.setUp()
        b = self.opened(ui_scale=200)
        self.assertGreater(b.f_body.metrics("linespace"), size100 * 1.6)
        self.assertEqual(scaling.px(100), 2 * px100)


    def test_auto_scale_on_a_4k_screen_steps_up(self):
        if self.root.winfo_screenwidth() < 3000:
            self.skipTest("needs a 3000+ px wide screen (run: xvfb-run -a -s '-screen 0 3840x2160x24' ...)")
        app = self.opened(ui_scale=0)
        self.assertGreaterEqual(app.factor, 1.5)
        wx, wy, ww, wh = scaling.work_area(self.root)
        self.assertLessEqual(self.root.winfo_width(), ww)
        self.assertLessEqual(self.root.winfo_height(), wh)


MIRROR = os.environ.get(
    "ORACLE_VIEWER_TEST_DB",
    "/workspace/tektribe/oracle/local_mirror/Overseer/akashic_research/embeddings/chroma/chroma_db/chroma.sqlite3")


@unittest.skipUnless(HAVE_DISPLAY and os.path.exists(MIRROR), "needs a display and the mirror database")
class MirrorGuiSmoke(GuiCase):
    def test_real_database_in_the_window(self):
        import time as _t
        from test_db import raw, snapshot
        before = snapshot(MIRROR)
        app = self.make()
        self.assertTrue(app.load_path(MIRROR, user=False))
        self.root.update()
        direct = dict(raw(MIRROR, "SELECT c.name, COUNT(*) FROM embeddings e JOIN segments s ON s.id=e.segment_id "
                                  "JOIN collections c ON c.id=s.collection GROUP BY c.name"))
        for name, n in direct.items():
            label = next(l for l, nm in app.coll_labels if nm == name)
            self.assertIn(f"({n:,})", label)
        doc = app.page.hits[0].document
        word = next(w for w in doc.split() if len(w.strip(".,;:!?()\"'")) >= 5).strip(".,;:!?()\"'")
        t0 = _t.perf_counter()
        app.q_var.set(word)
        app.run_search()
        self.root.update()
        self.assertLess(_t.perf_counter() - t0, 1.5)
        self.assertGreater(app.page.total, 0)
        self.assertTrue(tagged(app.results, "hl"))
        self.assertEqual(len(app.page.hits), min(app.settings.page_size, app.page.total))
        # Close the database without destroying this test's window (that left the next
        # Windows GUI test unable to take focus). The fixture window is torn down in _close.
        if app.db is not None:
            app.db.close()
            app.db = None
        self.assertEqual(snapshot(MIRROR), before)


if __name__ == "__main__":
    unittest.main()
