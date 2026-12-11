"""The TekSQL window, offscreen: start-up, the split title, opening a database, finding one in a folder, live
search, browsing, filters, the passage and its fonts, copying, Settings, About and the update check."""
import hashlib
import os
import shutil

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QDesktopServices, QGuiApplication  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from conftest import pump  # noqa: E402


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


# ---- start-up and title ---------------------------------------------------------------------------------
def test_starts_with_a_welcome_and_no_database(make_window):
    win = make_window()
    p = win.page
    assert win.windowTitle() == "TekSQL"
    assert p.results_stack.currentWidget() is p.empty and p.empty.buttons.isVisible()
    assert "No database open" in p.chip.text()
    assert not p.card.isEnabled()


def test_split_title_is_gold_tek_and_ember_sql(make_window):
    win = make_window()
    from teksql.gui.theme.manager import manager
    t = manager().theme
    assert (t.action.lower(), t.danger.lower()) == ("#d9a441", "#e5573b")        # TekTribe Ember
    for title in (win.titlebar.title, win.pages["about"].title):
        assert title.parts() == ("Tek", "SQL")
        assert '<span style="color:#d9a441">Tek</span><span style="color:#e5573b">SQL</span>' in title.text()


def test_title_colours_follow_the_theme(make_window, isolated_config):
    win = make_window()
    from teksql.gui.theme.manager import manager
    win.set_appearance(custom_action="#E8B85A")
    pump(0.2)
    assert manager().theme.action.lower() in win.titlebar.title.text().lower()


def test_reopens_the_last_database_on_start(make_window, fixture_db):
    path, facts = fixture_db
    win = make_window(database_path=path)
    win.auto_open()
    assert win.wait_idle()
    assert win.db is not None and win.result.total == facts["total"]


def test_missing_last_database_is_explained(make_window, tmp_path):
    win = make_window(database_path=str(tmp_path / "gone.sqlite3"))
    win.auto_open()
    assert win.db is None and "isn't there any more" in win.page.empty.text.text()


# ---- opening ----------------------------------------------------------------------------------------------
def test_open_database_shows_everything_and_never_changes_the_file(make_window, fixture_db, tmp_path):
    src, facts = fixture_db
    path = str(tmp_path / "chroma.sqlite3")
    shutil.copy(src, path)
    before = sha(path)
    win = make_window()
    win._ask_open_path = lambda: path
    win.page.btn_open.click()
    assert win.wait_idle()
    p = win.page
    assert win.db is not None and f"{facts['total']:,} chunks" in p.chip.text()
    assert p.path.toolTip() == path
    assert p.results.count() == min(facts["total"], win.settings.page_size)
    assert p.results_stack.currentWidget() is p.results
    assert win.settings.recent_databases[0] == path
    win.page.q.setText("lantern")
    win.run_search()
    win.close()
    assert sha(path) == before


def test_not_a_database_gives_a_plain_message(make_window, tmp_path):
    bad = tmp_path / "notes.sqlite3"
    bad.write_text("hello", encoding="utf-8")
    win = make_window()
    assert win.load_path(str(bad)) is False
    assert win.message is not None and win.message.title.text() == "Can't open this database"
    assert win.db is None


def test_recent_menu_lists_and_opens(make_window, fixture_db):
    path, _ = fixture_db
    win = make_window(recent_databases=[path])
    menu = win.recent_menu(win.page.btn_recent)
    assert [a.toolTip() for a in menu.actions()] == [path]
    menu.actions()[0].trigger()
    assert win.db is not None and win.db.path == path
    menu.close()


def test_recent_menu_when_empty_explains(make_window):
    win = make_window()
    assert win.recent_menu() is None and win.message.title.text() == "Recent databases"


# ---- find database in folder --------------------------------------------------------------------------------
def nest(fixture_db, root, *parts):
    d = root.joinpath(*parts)
    d.mkdir(parents=True)
    shutil.copy(fixture_db[0], d / "chroma.sqlite3")
    return str(d / "chroma.sqlite3")


def test_find_in_folder_with_one_database_opens_it(make_window, fixture_db, tmp_path):
    target = nest(fixture_db, tmp_path, "Overseer", "akashic_research", "embeddings", "chroma", "chroma_db")
    (tmp_path / "Overseer" / "plain.sqlite3").write_bytes(b"")
    win = make_window()
    win._ask_folder = lambda: str(tmp_path / "Overseer")
    win.page.btn_find.click()
    assert win.wait_idle()
    pump(0.1)
    assert win.db is not None and win.db.path == target
    assert win.message is None and win.settings.last_folder == str(tmp_path / "Overseer")


def test_find_in_folder_with_several_lets_you_pick(make_window, fixture_db, tmp_path):
    a = nest(fixture_db, tmp_path, "one")
    b = nest(fixture_db, tmp_path, "two")
    win = make_window()
    win._ask_folder = lambda: str(tmp_path)
    win.find_database_in_folder()
    assert win.wait_idle()
    pump(0.1)
    picker = win.picker
    assert picker is not None and picker.isVisible() and picker.list.count() == 2
    picked = picker.found[1].path
    picker.list.setCurrentRow(1)
    picker.open_btn.click()
    pump(0.05)
    assert win.picker is None and win.db.path == picked and picked in (a, b)


def test_picker_cancel_opens_nothing(make_window, fixture_db, tmp_path):
    nest(fixture_db, tmp_path, "one")
    nest(fixture_db, tmp_path, "two")
    win = make_window()
    win.start_folder_scan(str(tmp_path))
    assert win.wait_idle()
    pump(0.1)
    QTest.keyClick(win.picker, Qt.Key_Escape)
    pump(0.05)
    assert win.picker is None and win.db is None


def test_empty_folder_says_so(make_window, tmp_path):
    win = make_window()
    win.start_folder_scan(str(tmp_path))
    assert win.wait_idle()
    pump(0.05)
    assert win.message is not None and win.message.title.text() == "Couldn't find a database"


def test_scan_can_be_cancelled(make_window, tmp_path):
    for i in range(300):
        (tmp_path / f"d{i}" / "x").mkdir(parents=True)
    win = make_window()
    win.start_folder_scan(str(tmp_path))
    assert win.message.title.text() == "Looking for databases"
    win.message.buttons[0].click()                   # Cancel
    assert win.wait_idle()
    pump(0.05)
    assert win.db is None
    assert win.message is None or win.message.title.text() != "Couldn't find a database"


# ---- searching ---------------------------------------------------------------------------------------------
def test_enter_searches_and_highlights(make_window, fixture_db):
    win = make_window(fixture_db[0])
    p = win.page
    p.q.setText("lantern")
    QTest.keyClick(p.q, Qt.Key_Return)
    assert win.result.total >= 2 and win.terms == ["lantern"]
    first = p.results.item(0).data(Qt.UserRole)
    assert "background-color:#d9a441" in first.lower() and "lantern" in first.lower()
    assert "match" in p.status.text() and "lantern" in p.status.text()


def test_live_search_runs_after_a_pause_and_skips_short_fragments(make_window, fixture_db):
    win = make_window(fixture_db[0])
    p = win.page
    total = win.result.total
    QTest.keyClicks(p.q, "la")
    pump(0.4)
    assert win.wait_idle() and win.result.total == total            # 2 letters: no live search yet
    QTest.keyClicks(p.q, "ntern")
    assert win._live_timer.isActive()
    assert win.wait_idle()
    pump(0.05)
    assert win.result.terms == ["lantern"] and win.result.total < total


def test_live_search_can_be_switched_off(make_window, fixture_db):
    win = make_window(fixture_db[0], live_search=False)
    total = win.result.total
    QTest.keyClicks(win.page.q, "lantern")
    pump(0.4)
    assert not win._live_timer.isActive() and win.result.total == total


def choose(combo, i):
    """What a click on a drop-down entry does: the entry becomes current, then activated fires."""
    combo.setCurrentIndex(i)
    combo.activated.emit(i)


def test_match_order_and_collection(make_window, fixture_db):
    path, facts = fixture_db
    win = make_window(path)
    p = win.page
    win.page.q.setText("lantern keeper")
    win.run_search()
    all_words = win.result.total
    choose(p.mode, 1)                        # any word
    assert win.mode == "any" and win.result.total >= all_words
    choose(p.order, 2)
    assert win.order == "newest"
    idx = next(i for i, (_l, n) in enumerate(win.coll_labels) if n == "agent_memory")
    p.q.setText("")
    choose(p.coll, idx)
    assert win.collection == "agent_memory" and win.result.total == facts["agent_memory"]
    assert "Agent memory" in p.coll.currentText()


def test_paging_with_buttons_and_page_keys(make_window, fixture_db):
    path, facts = fixture_db
    win = make_window(path, page_size=25)
    p = win.page
    assert facts["total"] > 25 and p.btn_next.isEnabled() and not p.btn_prev.isEnabled()
    p.btn_next.click()
    assert win.result.offset == 25 and p.pager_label.text().startswith("26–")
    p.results.setFocus()
    QTest.keyClick(p.results, Qt.Key_PageUp)
    assert win.result.offset == 0


def test_arrow_keys_and_clicks_move_through_results(make_window, fixture_db):
    win = make_window(fixture_db[0])
    p = win.page
    assert win.sel == 0
    p.results.setFocus()
    QTest.keyClick(p.results, Qt.Key_Down)
    assert win.sel == 1
    rect = p.results.visualItemRect(p.results.item(2))
    QTest.mouseClick(p.results.viewport(), Qt.LeftButton, pos=rect.center())
    assert win.sel == 2
    assert win.current_hit().document.strip()[:20] in p.passage.toPlainText()


def test_filters_stack_and_remove(make_window, fixture_db):
    win = make_window(fixture_db[0])
    p = win.page
    total = win.result.total
    p.btn_add_filter.click()
    row = p.filter_rows[0]
    names = [row.key.itemText(i) for i in range(row.key.count())]
    assert "status" in names
    choose(row.key, names.index("status"))
    pump(0.05)
    row = p.filter_rows[0]
    assert row.op.currentText() == "is" and "different value" in row.hint.text()
    stable = [row.value.itemText(i) for i in range(row.value.count())].index("stable")
    choose(row.value, stable)
    narrowed = win.result.total
    assert 0 < narrowed < total
    assert all(h.metadata.get("status") == "stable" for h in win.result.hits)
    p.btn_add_filter.click()
    assert len(p.filter_rows) == 2
    p.filter_rows[0].remove.click()
    pump(0.05)
    assert len(win.filters) == 1 and win.result.total == total
    p.btn_clear.click()
    pump(0.05)
    assert win.filters == [] and p.filter_rows == []


def test_typed_filter_value_contains(make_window, fixture_db):
    win = make_window(fixture_db[0])
    win.add_filter()
    win.set_filter(0, key="title")
    pump(0.05)
    win.set_filter(0, op="contains")
    win.set_filter(0, value="lantern")
    assert win.result.total > 0 and all("lantern" in h.metadata["title"].lower() for h in win.result.hits)


# ---- the passage, fonts, copying ----------------------------------------------------------------------------
def test_passage_shows_text_fields_and_highlights(make_window, fixture_db):
    win = make_window(fixture_db[0])
    win.page.q.setText("lantern")
    win.run_search()
    p = win.page
    hit = win.current_hit()
    assert hit.document.strip()[:30] in p.passage.toPlainText()
    assert "ALL FIELDS" in p.fields.toPlainText() and hit.embedding_id in p.fields.toPlainText()
    assert "#d9a441" in p.passage.toHtml().lower()


def test_monospace_toggle_changes_the_passage_font_and_is_remembered(make_window, fixture_db):
    from teksql.gui.theme import fonts
    from teksql.settings import Settings
    win = make_window(fixture_db[0])
    p = win.page
    assert fonts.mono_family() not in p.passage.toHtml()
    p.mono.switch.click()
    assert win.settings.monospace_body is True and fonts.mono_family() in p.passage.toHtml()
    assert Settings.load().monospace_body is True
    win.open_settings("general")
    pump(0.1)
    win.settings_panel.close_panel()


def test_copy_buttons(make_window, fixture_db):
    win = make_window(fixture_db[0])
    p = win.page
    clip = QGuiApplication.clipboard()
    hit = win.current_hit()
    p.btn_copy_text.click()
    assert clip.text() == hit.document
    p.btn_copy_all.click()
    assert clip.text().startswith(win.current_hit().metadata.get("title", "")[:5]) and "chroma id:" in clip.text()
    assert p.btn_copy_path.isEnabled()
    p.btn_copy_path.click()
    assert clip.text() == hit.metadata["file_path"]
    assert p.copied.text() == "Copied the file path"


def test_state_survives_a_look_change(make_window, fixture_db):
    win = make_window(fixture_db[0])
    win.page.q.setText("lantern")
    win.run_search()
    win.select(1)
    win.add_filter()
    win.set_appearance(font_size=14)
    pump(0.3)
    p = win.page
    assert p.q.text() == "lantern" and win.sel == 1 and p.results.currentRow() == 1
    assert len(p.filter_rows) == 1 and win.db is not None


# ---- Settings and About -------------------------------------------------------------------------------------
def test_settings_sections_and_toggles_save(make_window):
    from teksql.settings import Settings
    win = make_window()
    win.open_settings()
    pump(0.1)
    panel = win.settings_panel
    assert list(panel.nav_buttons) == ["general", "database", "appearance", "updates"]
    win.update_setting(live_search=False, page_size=100)
    s = Settings.load()
    assert s.live_search is False and s.page_size == 100 and win.live.enabled is False


def test_settings_change_database_opens_it(make_window, fixture_db):
    win = make_window()
    win._ask_open_path = lambda: fixture_db[0]
    win.change_database()
    assert win.db is not None and win.db.path == fixture_db[0]


def test_clear_recent(make_window, fixture_db):
    win = make_window(fixture_db[0])
    assert win.settings.recent_databases
    win.clear_recent()
    pump(0.1)
    assert win.settings.recent_databases == []


def test_about_links_open_the_project_pages(make_window, monkeypatch):
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    win = make_window()
    win.navigate("about")
    about = win.pages["about"]
    about.gh.click()
    about.ov.click()
    win.page.gh.click()
    win.page.ov.click()
    assert opened == ["https://github.com/Napistu69/TekTribe-Oracle-Viewer", "https://overseer.ae"] * 2


def test_about_shows_version_former_name_and_copies_details(make_window, fixture_db):
    from teksql import APP_VERSION
    win = make_window(fixture_db[0])
    win.navigate("about")
    about = win.pages["about"]
    from PySide6.QtWidgets import QLabel
    texts = " ".join(l.text() for l in about.findChildren(QLabel))
    assert f"v{APP_VERSION}" in texts and "TekTribe Oracle Viewer" in texts
    assert "chroma" in about.info["database"].text()
    about.copy.click()
    clip = QGuiApplication.clipboard().text()
    assert clip.startswith(f"TekSQL {APP_VERSION}") and "Database:" in clip


def test_update_check_is_off_by_default_and_never_runs_by_itself(app, isolated_config, monkeypatch):
    from teksql import updates
    from teksql.gui.window import TekSQLWindow
    from teksql.settings import Settings
    calls = []
    monkeypatch.setattr(updates, "check_latest", lambda *a, **k: calls.append(1) or updates.UpdateResult(updates.LATEST, "ok"))
    assert Settings().check_updates_on_startup is False
    win = TekSQLWindow(Settings(), autoload=False)            # startup checks allowed, but the setting is off
    win.show()
    pump(1.8)
    assert calls == []
    win.close()
    win.deleteLater()


def test_update_check_when_asked_shows_a_newer_version(make_window, monkeypatch):
    from teksql import URL_GITHUB, updates
    monkeypatch.setattr(updates, "check_latest",
                        lambda *a, **k: updates.UpdateResult(updates.NEWER, "Version 9.0.0 is available.", "0.2.0",
                                                             "v9.0.0", URL_GITHUB + "/releases/tag/v9.0.0"))
    win = make_window()
    win.navigate("about")
    win.pages["about"].up.click()
    assert win.wait_idle()
    pump(0.05)
    assert win.toast is not None and "9.0.0" in win.pages["about"].update_status.text()
    assert win.page.btn_update.isVisibleTo(win.page) and "9.0.0" in win.page.btn_update.text()
