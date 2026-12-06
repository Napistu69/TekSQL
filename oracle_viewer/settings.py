"""User settings, stored under the "settings" key of config.json (see config.py)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from . import config
from . import theme
from .scaling import UI_SCALE_CHOICES, UI_SCALE_MAX

FONT_SIZE_MIN, FONT_SIZE_MAX, FONT_SIZE_DEFAULT = 7, 28, 10
PAGE_SIZES = (25, 50, 100, 200)
RECENT_MAX = 5


@dataclass
class Settings:
    # appearance
    font_family: str = ""            # "" = automatic (Segoe UI on Windows)
    font_size: int = FONT_SIZE_DEFAULT
    ui_scale: int = 0                # 0 = Auto, else 100..200 (percent)
    theme: str = theme.DEFAULT_THEME
    custom_text: str = ""
    custom_accent: str = ""
    custom_bg: str = ""
    custom_action: str = ""
    # behaviour
    database_path: str = ""          # last opened chroma.sqlite3
    last_folder: str = ""            # last folder chosen for “Find database in folder…”
    recent_databases: list = field(default_factory=list)  # up to RECENT_MAX paths, newest first
    open_last_on_start: bool = True
    page_size: int = 50
    monospace_body: bool = False     # passage text in a monospaced font (ASCII diagrams line up)
    live_search: bool = True         # search as you type (off = only when you press Enter or Search)
    remember_window: bool = True
    window_geometry: str = ""        # "WxH+X+Y", written on close when remember_window is on
    window_zoomed: bool = False
    check_updates_on_startup: bool = False   # off by default: the app is offline unless you ask

    # ------------------------------------------------------------ helpers
    def overrides(self) -> dict:
        return {"text": self.custom_text, "accent": self.custom_accent, "bg": self.custom_bg, "action": self.custom_action}

    def apply_theme(self) -> dict:
        return theme.apply(self.theme, self.overrides())

    def to_dict(self) -> dict:
        return asdict(self)

    def copy(self) -> "Settings":
        return Settings.from_dict(self.to_dict())

    @classmethod
    def from_dict(cls, raw: dict | None) -> "Settings":
        """Tolerant loader: wrong types or out-of-range values fall back to the default for that field."""
        d = cls()
        raw = raw if isinstance(raw, dict) else {}

        def text(key):
            v = raw.get(key)
            return v.strip() if isinstance(v, str) else getattr(d, key)

        def flag(key):
            v = raw.get(key)
            return v if isinstance(v, bool) else getattr(d, key)

        d.font_family = text("font_family")
        size = raw.get("font_size")
        if isinstance(size, (int, float)) and not isinstance(size, bool):
            d.font_size = int(min(FONT_SIZE_MAX, max(FONT_SIZE_MIN, round(size))))
        scale = raw.get("ui_scale")
        if isinstance(scale, (int, float)) and not isinstance(scale, bool):
            d.ui_scale = 0 if scale == 0 else int(min(UI_SCALE_MAX, max(100, round(scale))))
        t = raw.get("theme")
        d.theme = t if t in theme.PRESETS else theme.DEFAULT_THEME
        for key in ("custom_text", "custom_accent", "custom_bg", "custom_action"):
            setattr(d, key, theme.clean_hex(raw.get(key, "")))
        d.database_path = text("database_path")
        # last_folder: new name; older configs stored this as overseer_folder
        d.last_folder = text("last_folder") or (raw.get("overseer_folder").strip()
                                                if isinstance(raw.get("overseer_folder"), str) else "")
        rec = raw.get("recent_databases")
        if isinstance(rec, list):
            paths = []
            seen = set()
            for item in rec:
                if isinstance(item, str) and item.strip():
                    pth = item.strip()
                    key = pth.casefold()
                    if key not in seen:
                        seen.add(key)
                        paths.append(pth)
                    if len(paths) >= RECENT_MAX:
                        break
            d.recent_databases = paths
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

    @staticmethod
    def scale_label(percent: int) -> str:
        return "Auto" if not percent else f"{percent}%"

    @staticmethod
    def scale_choices() -> list[str]:
        return ["Auto"] + [f"{p}%" for p in UI_SCALE_CHOICES]

    @staticmethod
    def parse_scale(label: str) -> int:
        label = (label or "").strip().rstrip("%")
        if not label.isdigit():
            return 0
        n = int(label)
        if n <= 0:
            return 0
        return int(min(UI_SCALE_MAX, max(100, n)))


def _valid_geometry(geo: str) -> bool:
    import re
    return bool(re.match(r"^\d{3,5}x\d{3,5}[+-]-?\d{1,5}[+-]-?\d{1,5}$", geo))
