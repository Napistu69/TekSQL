"""Behaviour settings, stored under the "settings" key of config.json (see config.py).

The look (theme, font, text size, UI scale, custom colours) lives in appearance.json and is handled by the glass
kit. Oracle Viewer 0.1 kept font, size and scale here; legacy_look() hands those over once (see gui/app.py).
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from . import config

PAGE_SIZES = (25, 50, 100, 200)
RECENT_MAX = 5
LOOK_KEYS = ("font_family", "font_size", "ui_scale")      # what an Oracle Viewer 0.1 config may hand over


@dataclass
class Settings:
    database_path: str = ""          # last opened chroma.sqlite3
    last_folder: str = ""            # last folder chosen for "Find database in folder…"
    recent_databases: list = field(default_factory=list)  # up to RECENT_MAX paths, newest first
    open_last_on_start: bool = True
    page_size: int = 50
    monospace_body: bool = False     # passage text in a monospaced font (ASCII diagrams line up)
    live_search: bool = True         # search as you type (off = only when you press Enter or Search)
    remember_window: bool = True
    window_geometry: str = ""        # "WxH+X+Y", written on close when remember_window is on
    window_zoomed: bool = False
    check_updates_on_startup: bool = False   # off by default: the app is offline unless you ask

    def to_dict(self) -> dict:
        return asdict(self)

    def copy(self) -> "Settings":
        return Settings.from_dict(self.to_dict())

    @classmethod
    def from_dict(cls, raw: dict | None) -> "Settings":
        """Tolerant loader: wrong types or out-of-range values fall back to the default for that field.
        Keys from Oracle Viewer 0.1 that moved to appearance.json (theme, font, colours) are ignored here."""
        d = cls()
        raw = raw if isinstance(raw, dict) else {}

        def text(key):
            v = raw.get(key)
            return v.strip() if isinstance(v, str) else getattr(d, key)

        def flag(key):
            v = raw.get(key)
            return v if isinstance(v, bool) else getattr(d, key)

        d.database_path = text("database_path")
        # last_folder: new name; the earliest configs stored this as overseer_folder
        d.last_folder = text("last_folder") or (raw.get("overseer_folder").strip()
                                                if isinstance(raw.get("overseer_folder"), str) else "")
        d.recent_databases = _clean_paths(raw.get("recent_databases"), RECENT_MAX)
        ps = raw.get("page_size")
        d.page_size = ps if isinstance(ps, int) and not isinstance(ps, bool) and ps in PAGE_SIZES else d.page_size
        for key in ("open_last_on_start", "monospace_body", "live_search",
                    "remember_window", "window_zoomed", "check_updates_on_startup"):
            setattr(d, key, flag(key))
        geo = raw.get("window_geometry")
        d.window_geometry = geo if isinstance(geo, str) and _valid_geometry(geo) else ""
        return d

    @classmethod
    def load(cls) -> "Settings":
        return cls.from_dict(config.load().get("settings"))

    def save(self) -> None:
        config.update(settings=self.to_dict())

    def remember_database(self, path: str) -> None:
        """Put `path` at the front of the recent list (no duplicates, at most RECENT_MAX)."""
        path = (path or "").strip()
        if not path:
            return
        key = path.casefold()
        rest = [p for p in self.recent_databases if p.casefold() != key]
        self.recent_databases = [path] + rest[:RECENT_MAX - 1]
        self.database_path = path

    def forget_database(self, path: str) -> None:
        self.recent_databases = [p for p in self.recent_databases if p.casefold() != (path or "").casefold()]


def legacy_look() -> dict:
    """Font, text size and UI scale from an Oracle Viewer 0.1 config, for appearance.json. {} if there is none.
    The old colour themes (Emerald forest and friends) are not carried over: TekSQL starts on TekTribe Ember."""
    raw = config.legacy().get("settings")
    if not isinstance(raw, dict):
        return {}
    return {k: raw[k] for k in LOOK_KEYS if k in raw}


def _clean_paths(raw, limit: int) -> list:
    out, seen = [], set()
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, str) and item.strip():
            pth = item.strip()
            key = pth.casefold()
            if key not in seen:
                seen.add(key)
                out.append(pth)
            if len(out) >= limit:
                break
    return out


def _valid_geometry(geo: str) -> bool:
    return bool(re.match(r"^\d{3,5}x\d{3,5}[+-]-?\d{1,5}[+-]-?\d{1,5}$", geo))
