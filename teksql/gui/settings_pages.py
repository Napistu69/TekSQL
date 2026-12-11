"""TekSQL's own settings sections (the Appearance section comes from the glass kit). Changes save at once."""
from __future__ import annotations

from PySide6.QtWidgets import QVBoxLayout, QWidget

from ..settings import PAGE_SIZES
from .parts import breakable
from .theme.settings_kit import APPEARANCE, Section, SettingRow, combo, section
from .theme.widgets import ToggleSwitch, button, label


def sections(win) -> list[Section]:
    s = win.settings

    def toggle(attr):
        t = ToggleSwitch(getattr(s, attr))
        t.toggled.connect(lambda on: win.update_setting(**{attr: on}))
        return t

    def general():
        per = combo([str(n) for n in PAGE_SIZES], PAGE_SIZES.index(s.page_size) if s.page_size in PAGE_SIZES else 1)
        per.setAccessibleName("Results per page")
        per.currentIndexChanged.connect(lambda i: win.update_setting(page_size=PAGE_SIZES[i]))
        return section("General", [
            SettingRow("Search as you type", "Results update after a short pause once you have typed three letters. "
                       "Off: only when you press Enter or Search.", toggle("live_search")),
            SettingRow("Results per page", "How many passages the list shows before Next.", per),
            SettingRow("Monospaced passage text", "Shows the passage in a monospaced font so ASCII diagrams line up. "
                       "Same as the Monospace text switch under the passage.", toggle("monospace_body")),
            SettingRow("Remember the window size", "Opens where and how big it was last time.", toggle("remember_window")),
        ])

    def database():
        change = button("Change…")
        change.keep_full_text = True
        change.clicked.connect(win.change_database)
        clear = button("Clear the list")
        clear.keep_full_text = True
        clear.clicked.connect(win.clear_recent)
        current = s.database_path or "None chosen yet"
        recent = QWidget()
        rv = QVBoxLayout(recent)
        rv.setContentsMargins(0, 0, 0, 0)
        for p in s.recent_databases or ["None yet"]:
            rv.addWidget(label(breakable(p), "caption", wrap=True))
        return section("Database", [
            SettingRow("Database file", breakable(current) + "\nAlways opened read-only. Changing it opens the new file "
                       "straight away.", change),
            SettingRow("Open the last database when TekSQL starts", "", toggle("open_last_on_start")),
            SettingRow("Recent databases", "The list under Recent ▾ (the last five).", clear),
            recent,
        ], intro="TekSQL searches local Chroma databases (chroma.sqlite3), such as the Oracle corpus and agent "
                 "memory. It never writes to them.")

    def updates_section():
        check = button("Check now")
        check.keep_full_text = True
        check.clicked.connect(lambda: win.check_updates(manual=True))
        win.w_update_status = label(win.update_status, "caption", wrap=True)
        return section("Updates", [
            SettingRow("Check for updates at start-up",
                       "Off by default. When on, TekSQL asks GitHub once at start-up if a newer version exists. "
                       "Nothing about you or your database is sent.", toggle("check_updates_on_startup")),
            SettingRow("Check for a newer TekSQL now", "", check),
            win.w_update_status,
        ])

    return [Section("general", "General", "sliders", general), Section("database", "Database", "folder", database),
            Section(APPEARANCE, "Appearance", "palette"), Section("updates", "Updates", "retry", updates_section)]
