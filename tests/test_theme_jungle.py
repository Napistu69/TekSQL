"""Jungle theme, the plain "Ember" name, and old "TekTribe Ember" settings still loading (audit 2026-12-15)."""
import json

from teksql.gui.theme import DEFAULT_THEME, THEMES, Appearance, ThemeManager, manager, set_manager
from teksql.gui.theme.brand import role_colour


def test_default_theme_is_called_ember():
    assert DEFAULT_THEME == "ember" and Appearance().theme == "ember"
    assert THEMES["ember"].label == "Ember"
    assert not any("TekTribe" in t.label for t in THEMES.values())
    assert list(THEMES)[:2] == ["ember", "jungle"]


def test_jungle_has_napistus_colours():
    j = THEMES["jungle"]
    assert j.label == "Jungle"
    assert (j.text, j.accent, j.base_top, j.action) == ("#FFFFFF", "#55FF00", "#00AA00", "#00FF7F")
    assert j.accent_fg == "#55FF00"            # accent drawn as text is the accent itself (bright lime on the green glass)
    assert THEMES["ember"].accent_fg == THEMES["ember"].accent


def test_old_tektribe_ember_setting_loads_as_ember(tmp_path):
    f = tmp_path / "appearance.json"
    f.write_text(json.dumps({"theme": "tektribe", "font_size": 16}), encoding="utf-8")
    a = Appearance.load(f)
    assert (a.theme, a.font_size) == ("ember", 16)
    assert Appearance.from_dict({"theme": "jungle"}).theme == "jungle"
    assert Appearance.from_dict({"theme": "no-such-theme"}).theme == "ember"


def test_jungle_saves_and_reloads(tmp_path):
    f = tmp_path / "appearance.json"
    Appearance(theme="jungle").save(f)
    assert Appearance.load(f).theme == "jungle"


def test_accent_title_colour_is_readable_on_jungle():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    old = manager()
    try:
        set_manager(ThemeManager(Appearance(theme="jungle")))
        assert role_colour("accent").name().upper() == "#55FF00"
        set_manager(ThemeManager(Appearance(theme="ember")))
        assert role_colour("accent").name().upper() == THEMES["ember"].accent.upper()
        from teksql.gui.pages import title_roles
        assert title_roles() == ("action", "danger")          # Ember: gold "Tek" + ember-red "SQL"
        set_manager(ThemeManager(Appearance(theme="jungle")))
        assert title_roles() == ("action", "text")            # Jungle: spring-green "Tek" + white "SQL"
    finally:
        set_manager(old)
    assert app is not None


def test_jungle_accent_text_is_readable_on_glass():
    """Same check as TekPad: accent used as text on the frosted panels is drawn in accent_fg."""
    from teksql.gui.theme.colour import contrast
    from teksql.gui.theme.custom import panel_colour
    j = THEMES["jungle"]
    assert contrast(j.accent_fg, panel_colour(j)) >= 3.0
