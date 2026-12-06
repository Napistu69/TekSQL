"""Tk GUI for the TekTribe Oracle Viewer."""
from __future__ import annotations

import bisect
import os
import re
import sqlite3
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from tkinter import filedialog, messagebox, ttk

from . import APP_VERSION, URL_GITHUB, URL_OVERSEER, config, scaling, updates
from . import theme as T
from .describe import describe, details_text, ordered_fields
from .dialogs import AboutDialog, SettingsDialog, style_titlebar
from .live_search import LIVE_DEBOUNCE_MS, LiveSearch
from .oracle_db import (DB_NAME, FRIENDLY, Filter, Hit, MultipleDatabasesError, OracleDB, OracleDbError, SearchPage,
                        highlight_spans, make_snippet)
from .scaling import hair, px
from .settings import RECENT_MAX, Settings
from .widgets import FlatButton, Link, Panel, StatusPill, logo_image

UI_FONTS = ["Segoe UI Variable Text", "Segoe UI", "Inter", "Noto Sans", "DejaVu Sans"]
MONO_FONTS = ["Cascadia Mono", "Consolas", "JetBrains Mono", "DejaVu Sans Mono"]
MODE_LABELS = {"all": "all words", "any": "any word", "phrase": "exact phrase"}
ORDER_LABELS = {"best": "best match first", "oldest": "oldest first", "newest": "newest first"}
OPS = {"is": "is", "contains": "contains"}
ALL_LABEL = "All collections"
EMPTY_HELP = ("Pick a Chroma database to begin.\n\n"
              "• “Open database…” lets you choose the file yourself\n  (usually named chroma.sqlite3).\n"
              "• “Find database in folder…” looks through a folder you pick\n  and lists any Chroma databases it finds.\n\n"
              "Oracle Viewer only ever reads. It cannot change your database.")


def enable_windows_dpi_awareness() -> str:
    return scaling.make_dpi_aware()


def _pick_font(root, names, fallback):
    fams = set(tkfont.families(root))
    return next((n for n in names if n in fams), fallback)


class App:
    def __init__(self, root: tk.Tk, settings: Settings | None = None, autoload: bool = True):
        self.root = root
        self.settings = settings or Settings.load()
        self.db: OracleDB | None = None
        self.page: SearchPage | None = None
        self.sel: int | None = None            # index into self.page.hits
        self.terms: list[str] = []
        self.banner = ""                       # message shown when no database is open / last open failed
        self.status_msg = "Ready"
        self.update_result: updates.UpdateResult | None = None
        self._checking = False
        self._after: list = []
        self.live = LiveSearch(enabled=getattr(self.settings, "live_search", True))
        self._scan_cancel = None
        self._scan_win = None
        self._scan_done = False
        self.shell: tk.Frame | None = None
        self.coll_labels: list[tuple[str, str | None]] = [(ALL_LABEL, None)]
        self.filter_rows: list = []
        self.events: list = []

        self.settings.apply_theme()
        self.factor = scaling.resolve(root, self.settings.ui_scale)
        scaling.apply_to_tk(root, self.factor)
        self.f_body = self.f_small = self.f_head = self.f_title = self.f_btn = self.f_cta = self.f_mono = None
        self._fonts()
        self._init_vars()
        self._styles()
        root.title(f"Oracle Viewer  ·  v{APP_VERSION}")
        root.configure(bg=T.VOID)
        self._icon()
        self._build_shell()
        self._place_window(first=True)
        scaling.clamp_when_mapped(root)
        style_titlebar(root, T.is_dark(T.VOID))
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.bind("<Control-comma>", lambda e: self.open_settings())
        root.bind("<F1>", lambda e: self.open_about())
        root.bind("<Control-o>", lambda e: self.open_database())
        root.bind("<Control-f>", lambda e: self._focus_search())
        if autoload:
            self.root.after(50, self.auto_open)
        if self.settings.check_updates_on_startup:
            self.root.after(1500, lambda: self.check_updates(manual=False))

    # ------------------------------------------------------------------ setup
    def _fonts(self):
        s = self.settings
        families = set(tkfont.families(self.root))
        self.default_family = _pick_font(self.root, UI_FONTS, "TkDefaultFont")
        family = s.font_family if s.font_family in families else self.default_family
        mono = _pick_font(self.root, MONO_FONTS, "TkFixedFont")
        n = s.font_size
        specs = {
            "f_body": dict(family=family, size=n), "f_small": dict(family=family, size=max(7, n - 1)),
            "f_head": dict(family=family, size=max(7, n - 1), weight="bold"),
            "f_title": dict(family=family, size=n + 6, weight="bold"), "f_btn": dict(family=family, size=n, weight="bold"),
            "f_cta": dict(family=family, size=n + 2, weight="bold"), "f_mono": dict(family=mono, size=n),
        }
        for name, spec in specs.items():
            font = getattr(self, name)
            if font is None:
                setattr(self, name, tkfont.Font(**spec))
            else:
                font.configure(**spec)

    def _init_vars(self):
        """Variables outlive the widgets, so the whole UI can be rebuilt without losing what was typed."""
        self.q_var = tk.StringVar()
        self.coll_var = tk.StringVar(value=ALL_LABEL)
        self.mode_var = tk.StringVar(value=MODE_LABELS["all"])
        self.order_var = tk.StringVar(value=ORDER_LABELS["best"])
        self.filter_state: list[dict] = []     # each: {"key": StringVar, "op": StringVar, "value": StringVar}

    def _styles(self):
        st = ttk.Style(self.root)
        st.theme_use("clam")
        arrow = px(16)
        row_h = max(px(28), self.f_body.metrics("linespace") + px(12))
        st.configure(".", background=T.VOID_PANEL, foreground=T.TEXT, fieldbackground=T.VOID_RAISED,
                     bordercolor=T.VOID_LINE, lightcolor=T.VOID_LINE, darkcolor=T.VOID_LINE, troughcolor=T.VOID_RAISED,
                     focuscolor=T.TEAL, selectbackground=T.TEAL_DIM, selectforeground=T.ICE, font=self.f_body)
        st.configure("Treeview", background=T.VOID_RAISED, fieldbackground=T.VOID_RAISED, foreground=T.TEXT,
                     rowheight=row_h, borderwidth=0, font=self.f_body)
        st.map("Treeview", background=[("selected", T.TEAL_DIM)], foreground=[("selected", T.ICE)])
        st.configure("Vertical.TScrollbar", background=T.VOID_LINE, troughcolor=T.VOID_RAISED, arrowcolor=T.TEXT_MUTED,
                     bordercolor=T.VOID_RAISED, gripcount=0, arrowsize=arrow)
        st.map("Vertical.TScrollbar", background=[("active", T.TEAL_DIM)])
        st.configure("TCombobox", fieldbackground=T.VOID_RAISED, background=T.VOID_RAISED, foreground=T.TEXT,
                     arrowcolor=T.CYAN, bordercolor=T.VOID_LINE, padding=px(4), arrowsize=arrow)
        st.map("TCombobox", fieldbackground=[("readonly", T.VOID_RAISED)], foreground=[("readonly", T.TEXT)],
               selectbackground=[("readonly", T.VOID_RAISED)], selectforeground=[("readonly", T.TEXT)],
               bordercolor=[("focus", T.TEAL)])
        st.configure("TSpinbox", fieldbackground=T.VOID_RAISED, background=T.VOID_RAISED, foreground=T.TEXT,
                     arrowcolor=T.CYAN, bordercolor=T.VOID_LINE, padding=px(4), arrowsize=arrow)
        st.configure("Void.TCheckbutton", background=T.VOID_PANEL, foreground=T.TEXT_MUTED, indicatorbackground=T.VOID_RAISED,
                     indicatorforeground=T.CYAN, font=self.f_small, indicatorsize=px(14), indicatormargin=px(4))
        st.map("Void.TCheckbutton", background=[("active", T.VOID_PANEL)], indicatorbackground=[("selected", T.TEAL_DIM)])
        self.root.option_add("*TCombobox*Listbox.background", T.VOID_RAISED)
        self.root.option_add("*TCombobox*Listbox.foreground", T.TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", T.TEAL_DIM)
        self.root.option_add("*TCombobox*Listbox.selectForeground", T.ICE)
        self.root.option_add("*TCombobox*Listbox.font", self.f_body)

    def _icon(self):
        here = os.path.join(getattr(sys, "_MEIPASS", config.app_dir()), "assets", "icon.png")
        try:
            self._icon_img = tk.PhotoImage(file=here)
            self.root.iconphoto(True, self._icon_img)
        except Exception:
            pass

    def entry(self, parent, var, **kw):
        return tk.Entry(parent, textvariable=var, bg=T.VOID_RAISED, fg=T.TEXT, insertbackground=T.CYAN,
                        relief="flat", highlightthickness=hair(), highlightbackground=T.VOID_LINE, highlightcolor=T.TEAL,
                        font=self.f_body, disabledbackground=T.VOID_PANEL, readonlybackground=T.VOID_PANEL, **kw)

    def label(self, parent, text, muted=True, font=None, **kw):
        return tk.Label(parent, text=text, bg=kw.pop("bg", T.VOID_PANEL), fg=T.TEXT_MUTED if muted else T.TEXT,
                        font=font or self.f_small, **kw)

    def combo(self, parent, var, values, width=18, **kw):
        cb = ttk.Combobox(parent, textvariable=var, values=values, state="readonly", width=width, font=self.f_body, **kw)
        return cb

    # ------------------------------------------------------------------ display info
    def auto_percent(self) -> int:
        return int(round(scaling.auto_factor(self.root) * 100))

    def db_summary(self) -> str:
        if self.db is None:
            return "none open"
        mode = "read-only snapshot (file was in use)" if self.db.maybe_stale else "read-only"
        counts = ", ".join(f"{c.name} {c.count:,}" for c in self.db.collections)
        return f"{self.db.path}  ({mode}; {counts})"

    def display_summary(self) -> str:
        mode = "Auto" if not self.settings.ui_scale else "manual"
        dpi = scaling.detect_dpi(self.root)
        wx, wy, ww, wh = scaling.work_area(self.root)
        return (f"UI scale {self.factor * 100:.0f}% ({mode}), system {dpi:.0f} DPI, "
                f"screen {self.root.winfo_screenwidth()}x{self.root.winfo_screenheight()}, work area {ww}x{wh}")

    # ------------------------------------------------------------------ layout
    def _build_shell(self):
        if self.shell is not None:
            self.shell.destroy()
        self.filter_rows = []
        self.shell = tk.Frame(self.root, bg=T.VOID)
        self.shell.pack(fill="both", expand=True)
        self._build(self.shell)
        self._after_build()

    def _build(self, parent):
        pad = px(18)
        # ---- header
        head = tk.Frame(parent, bg=T.VOID)
        head.pack(fill="x", padx=pad, pady=(px(14), px(8)))
        self._logo = logo_image(px(44))
        if self._logo is not None:
            tk.Label(head, image=self._logo, bg=T.VOID).pack(side="left", padx=(0, px(12)))
        titles = tk.Frame(head, bg=T.VOID)
        titles.pack(side="left")
        tk.Label(titles, text="Oracle Viewer", bg=T.VOID, fg=T.GOLD, font=self.f_title, anchor="w").pack(anchor="w")
        tk.Label(titles, text="Search and browse your local Oracle and agent memory. Read-only.", bg=T.VOID,
                 fg=T.TEXT_MUTED, font=self.f_small, anchor="w").pack(anchor="w")
        right = tk.Frame(head, bg=T.VOID)
        right.pack(side="right")
        self.btn_settings = FlatButton(right, "⚙ Settings", self.open_settings, kind="bare", font=self.f_small)
        self.btn_about = FlatButton(right, "About", self.open_about, kind="bare", font=self.f_small)
        self.btn_folder = FlatButton(right, "Find database in folder…", self.find_database_in_folder, font=self.f_btn)
        self.btn_open = FlatButton(right, "Open database…", self.open_database, kind="primary", font=self.f_btn)
        self.btn_recent = FlatButton(right, "Recent databases", self.open_recent_menu, font=self.f_small)
        for b in (self.btn_settings, self.btn_about):
            b.pack(side="right", padx=(px(4), 0))
        self.btn_folder.pack(side="right", padx=(px(8), px(8)))
        self.btn_open.pack(side="right")
        self.btn_recent.pack(side="right", padx=(0, px(8)))

        # ---- database line
        info = tk.Frame(parent, bg=T.VOID)
        info.pack(fill="x", padx=pad, pady=(0, px(8)))
        self.pill = StatusPill(info, self.f_small)
        self.pill.pack(side="left")
        self.path_lbl = tk.Label(info, text="", bg=T.VOID, fg=T.TEXT_MUTED, font=self.f_small, anchor="w", justify="left")
        self.path_lbl.pack(side="left", padx=(px(12), 0), fill="x", expand=True)
        self.path_lbl.bind("<Configure>", lambda e: self.path_lbl.config(wraplength=max(px(200), e.width)))

        # ---- footer (packed before the body so it is always visible)
        foot = tk.Frame(parent, bg=T.VOID)
        foot.pack(side="bottom", fill="x", padx=pad, pady=(px(4), px(10)))
        self.status_lbl = tk.Label(foot, text=self.status_msg, bg=T.VOID, fg=T.TEXT_MUTED, font=self.f_small, anchor="w")
        self.status_lbl.pack(side="left")
        self.update_lbl = tk.Label(foot, text="", bg=T.VOID, fg=T.GOLD, font=self.f_small, cursor="hand2")
        self.update_lbl.bind("<ButtonRelease-1>", lambda e: self._open_release_page())
        self.update_lbl.pack(side="left", padx=(px(14), 0))
        Link(foot, "overseer.ae", URL_OVERSEER, self.f_small).pack(side="right")
        tk.Label(foot, text="  ·  ", bg=T.VOID, fg=T.TEXT_MUTED, font=self.f_small).pack(side="right")
        Link(foot, "GitHub", URL_GITHUB, self.f_small).pack(side="right")

        # ---- search panel
        panel = Panel(parent, "Search", self.f_head)
        panel.pack(fill="x", padx=pad, pady=(0, px(8)))
        b = panel.body
        row1 = tk.Frame(b, bg=T.VOID_PANEL)
        row1.pack(fill="x")
        self.cb_coll = self.combo(row1, self.coll_var, [lbl for lbl, _ in self.coll_labels], width=34)
        self.cb_coll.pack(side="left")
        self.cb_coll.bind("<<ComboboxSelected>>", lambda e: self._on_collection())
        self.q_entry = self.entry(row1, self.q_var)
        self.q_entry.pack(side="left", fill="x", expand=True, padx=(px(10), px(10)), ipady=px(3))
        self.q_entry.bind("<Return>", lambda e: self.run_search())
        self.q_entry.bind("<KeyRelease>", self._on_query_key)
        self.btn_search = FlatButton(row1, "Search", self.run_search, kind="primary", font=self.f_btn, padx=20)
        self.btn_search.pack(side="left")
        self.btn_clear = FlatButton(row1, "Clear", self.clear_search, kind="ghost", font=self.f_small)
        self.btn_clear.pack(side="left", padx=(px(6), 0))

        row2 = tk.Frame(b, bg=T.VOID_PANEL)
        row2.pack(fill="x", pady=(px(8), 0))
        self.label(row2, "Match").pack(side="left")
        cb = self.combo(row2, self.mode_var, list(MODE_LABELS.values()), width=12)
        cb.pack(side="left", padx=(px(6), px(14)))
        cb.bind("<<ComboboxSelected>>", lambda e: self.run_search())
        self.label(row2, "Order").pack(side="left")
        cb = self.combo(row2, self.order_var, list(ORDER_LABELS.values()), width=16)
        cb.pack(side="left", padx=(px(6), px(14)))
        cb.bind("<<ComboboxSelected>>", lambda e: self.run_search())
        self.btn_addf = FlatButton(row2, "+ Add filter", self.add_filter, kind="secondary", font=self.f_small, padx=10, pady=3)
        self.btn_addf.pack(side="left")
        self.label(row2, "Part of a word counts: “myk” finds “Mykes”. Capitals don't matter.").pack(side="right")
        self.filters_box = tk.Frame(b, bg=T.VOID_PANEL)
        self.filters_box.pack(fill="x")

        # ---- body: results | detail
        body = tk.PanedWindow(parent, orient="horizontal", bg=T.VOID_LINE, sashwidth=px(6), sashrelief="flat", bd=0,
                              opaqueresize=True)
        body.pack(fill="both", expand=True, padx=pad, pady=(0, px(4)))
        self.body = body
        left = tk.Frame(body, bg=T.VOID_PANEL, highlightthickness=hair(), highlightbackground=T.VOID_LINE)
        right_pane = tk.Frame(body, bg=T.VOID_PANEL, highlightthickness=hair(), highlightbackground=T.VOID_LINE)
        body.add(left, minsize=px(320), stretch="always", width=px(560))
        body.add(right_pane, minsize=px(320), stretch="always")
        self._build_results(left)
        self._build_detail(right_pane)

    def _text_widget(self, parent, **kw):
        t = tk.Text(parent, bg=T.VOID_RAISED, fg=T.TEXT, insertbackground=T.CYAN, relief="flat", wrap="word",
                    highlightthickness=0, bd=0, padx=px(12), pady=px(8), font=self.f_body, cursor="arrow",
                    selectbackground=T.TEAL_DIM, selectforeground=T.ICE, takefocus=True, **kw)
        return t

    def _build_results(self, parent):
        bar = tk.Frame(parent, bg=T.VOID_PANEL)
        bar.pack(side="bottom", fill="x", padx=px(10), pady=(px(6), px(8)))
        self.btn_prev = FlatButton(bar, "◀ Previous", lambda: self.go_page(-1), font=self.f_small, padx=10, pady=4)
        self.btn_next = FlatButton(bar, "Next ▶", lambda: self.go_page(1), font=self.f_small, padx=10, pady=4)
        self.pager_lbl = tk.Label(bar, text="", bg=T.VOID_PANEL, fg=T.TEXT, font=self.f_small)
        self.btn_prev.pack(side="left")
        self.pager_lbl.pack(side="left", padx=px(12))
        self.btn_next.pack(side="left")
        self.results = self._text_widget(parent)
        sb = ttk.Scrollbar(parent, orient="vertical", command=self.results.yview)
        self.results.configure(yscrollcommand=sb.set, state="disabled")
        sb.pack(side="right", fill="y")
        self.results.pack(side="left", fill="both", expand=True)
        r = self.results
        r.tag_configure("empty", foreground=T.TEXT_MUTED, font=self.f_body, spacing1=px(4), lmargin1=px(6), lmargin2=px(6))
        r.tag_configure("head", foreground=T.GOLD, font=self.f_btn, spacing1=px(8))
        r.tag_configure("meta", foreground=T.TEXT_MUTED, font=self.f_small)
        r.tag_configure("snip", foreground=T.TEXT, font=self.f_body, spacing3=px(8))
        r.tag_configure("picked", background=T.TEAL_DIM, foreground=T.ICE)
        r.tag_configure("hl", background=T.GOLD, foreground=T.TEXT_ON_GOLD)
        r.tag_raise("picked")
        r.tag_raise("hl")
        r.bind("<Button-1>", self._on_result_click)
        r.bind("<Up>", lambda e: self._step_sel(-1))
        r.bind("<Down>", lambda e: self._step_sel(1))
        r.bind("<Prior>", lambda e: self.go_page(-1))
        r.bind("<Next>", lambda e: self.go_page(1))
        r.bind("<MouseWheel>", lambda e: r.yview_scroll(-1 if e.delta > 0 else 1, "units") or "break")
        r.bind("<Button-4>", lambda e: r.yview_scroll(-1, "units") or "break")
        r.bind("<Button-5>", lambda e: r.yview_scroll(1, "units") or "break")
        self._hit_starts: list[int] = []
        self._hit_ends: list[int] = []

    def _build_detail(self, parent):
        bar = tk.Frame(parent, bg=T.VOID_PANEL)
        bar.pack(side="bottom", fill="x", padx=px(10), pady=(px(6), px(8)))
        self.btn_copy_text = FlatButton(bar, "Copy text", self.copy_text, font=self.f_small, padx=10, pady=4)
        self.btn_copy_all = FlatButton(bar, "Copy with details", self.copy_details, font=self.f_small, padx=10, pady=4)
        self.btn_copy_path = FlatButton(bar, "Copy file path", self.copy_path, kind="ghost", font=self.f_small, padx=10, pady=4)
        for b in (self.btn_copy_text, self.btn_copy_all, self.btn_copy_path):
            b.pack(side="left", padx=(0, px(6)))
        self.copy_lbl = tk.Label(bar, text="", bg=T.VOID_PANEL, fg=T.TEAL, font=self.f_small)
        self.copy_lbl.pack(side="left", padx=px(6))
        self.v_mono = tk.BooleanVar(value=self.settings.monospace_body)
        self.chk_mono = ttk.Checkbutton(bar, text="Monospace text", variable=self.v_mono,
                                        command=self.toggle_monospace, style="Void.TCheckbutton")
        self.chk_mono.pack(side="right")
        pw = tk.PanedWindow(parent, orient="vertical", bg=T.VOID_LINE, sashwidth=px(6), sashrelief="flat", bd=0)
        pw.pack(fill="both", expand=True)
        top = tk.Frame(pw, bg=T.VOID_RAISED)
        bottom = tk.Frame(pw, bg=T.VOID_RAISED)
        pw.add(top, minsize=px(120), stretch="always", height=px(300))
        pw.add(bottom, minsize=px(80), stretch="always")
        self.detail = self._text_widget(top)
        sb = ttk.Scrollbar(top, orient="vertical", command=self.detail.yview)
        self.detail.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.detail.pack(side="left", fill="both", expand=True)
        self.meta = self._text_widget(bottom)
        sb2 = ttk.Scrollbar(bottom, orient="vertical", command=self.meta.yview)
        self.meta.configure(yscrollcommand=sb2.set)
        sb2.pack(side="right", fill="y")
        self.meta.pack(side="left", fill="both", expand=True)
        d = self.detail
        d.tag_configure("title", foreground=T.GOLD, font=self.f_cta, spacing3=px(2))
        d.tag_configure("sub", foreground=T.TEXT_MUTED, font=self.f_small, spacing3=px(10))
        body_font = self.f_mono if self.settings.monospace_body else self.f_body
        d.tag_configure("body", foreground=T.TEXT, font=body_font, spacing2=px(2))
        d.tag_configure("empty", foreground=T.TEXT_MUTED, font=body_font)
        d.tag_configure("hl", background=T.GOLD, foreground=T.TEXT_ON_GOLD)
        d.tag_raise("hl")
        m = self.meta
        tab = px(170)
        m.tag_configure("key", foreground=T.TEXT_MUTED, font=self.f_small, tabs=(tab,), lmargin1=px(0), lmargin2=tab)
        m.tag_configure("val", foreground=T.TEXT, font=self.f_small)
        m.tag_configure("line", tabs=(tab,), lmargin1=0, lmargin2=tab, spacing1=px(2))
        m.tag_configure("head", foreground=T.TEXT_MUTED, font=self.f_head, spacing3=px(4))
        for t in (self.detail, self.meta):
            t.configure(state="disabled")
            t.bind("<Button-1>", lambda e, w=t: w.focus_set())

    def _after_build(self):
        """Re-fill widgets after a (re)build from state that outlives them."""
        self._paint_pill()
        self._refresh_collections()
        self._rebuild_filter_rows()
        self._paint_update_label()
        if self.page is not None:
            self.render_results(self.page, keep_sel=True)
        else:
            self._show_empty(self.banner or EMPTY_HELP)
        self.show_detail()

    # ------------------------------------------------------------------ window placement
    def chrome_minimums(self) -> tuple[int, int]:
        return px(760), px(520)

    def _place_window(self, first=False, old_factor=None):
        root = self.root
        root.update_idletasks()
        wx, wy, ww, wh = scaling.work_area(root)
        deco_w, deco_h = scaling.decoration(root)
        max_w, max_h = max(80, ww - deco_w), max(80, wh - deco_h)
        root.minsize(min(px(640), max_w), min(px(420), max_h))
        try:
            root.maxsize(max_w, max_h)
        except tk.TclError:
            pass
        mw, mh = self.chrome_minimums()
        if first:
            w, h = min(px(1240), max_w), min(px(800), max_h)
            x, y = wx + (ww - w) // 2, wy + (wh - h) // 3
            m = re.match(r"^(\d+)x(\d+)([+-]-?\d+)([+-]-?\d+)$", self.settings.window_geometry or "")
            if self.settings.remember_window and m:
                w, h = min(max_w, max(int(m[1]), min(px(640), max_w))), min(max_h, max(int(m[2]), min(px(420), max_h)))
                x, y = int(m[3]), int(m[4])
            scaling.clamp_window(root, width=w, height=h, x=x, y=y, grow=True, min_width=min(mw, max_w), min_height=min(mh, max_h))
            if self.settings.remember_window and self.settings.window_zoomed:
                try:
                    root.state("zoomed")
                except tk.TclError:
                    pass
        else:
            ratio = (self.factor / old_factor) if old_factor else 1.0
            w = min(max_w, int(round(root.winfo_width() * ratio)))
            h = min(max_h, int(round(root.winfo_height() * ratio)))
            scaling.clamp_window(root, width=w, height=h, grow=True, min_width=min(mw, max_w), min_height=min(mh, max_h))

    # ------------------------------------------------------------------ opening databases
    def auto_open(self):
        """On start: reopen the last database if the setting is on; otherwise show the welcome."""
        path = self.settings.database_path
        if self.settings.open_last_on_start and path:
            if os.path.exists(path):
                self.load_path(path, user=False)
            else:
                self.banner = (f"The database I opened last time isn't there any more:\n{path}\n\n" + EMPTY_HELP)
                self._show_empty(self.banner)

    def open_database(self):
        start = os.path.dirname(self.settings.database_path) if self.settings.database_path else (
            self.settings.last_folder or "")
        path = filedialog.askopenfilename(
            parent=self.root, title="Open a Chroma database (chroma.sqlite3)",
            initialdir=start if start and os.path.isdir(start) else None,
            filetypes=[("Chroma database", DB_NAME), ("SQLite files", "*.sqlite3 *.sqlite *.db"), ("All files", "*.*")])
        if path:
            self.load_path(path, user=True)

    def find_database_in_folder(self):
        start = self.settings.last_folder or (
            os.path.dirname(self.settings.database_path) if self.settings.database_path else "")
        folder = filedialog.askdirectory(parent=self.root, title="Pick a folder to search for Chroma databases",
                                         initialdir=start if start and os.path.isdir(start) else None, mustexist=True)
        if not folder:
            return
        self.settings.last_folder = folder
        try:
            self.settings.save()
        except OSError:
            pass
        self.start_folder_scan(folder)

    def start_folder_scan(self, folder: str):
        """Walk `folder` in a background thread and then open / pick / warn. Cancellable."""
        if self._scan_cancel is not None and not self._scan_done:
            self._scan_cancel.set()
        cancel = threading.Event()
        self._scan_cancel = cancel
        self._scan_done = False
        self._show_scan_progress(folder, cancel)

        # The worker only writes into this dict. Tk is not thread-safe, so the main
        # loop polls for progress and the result (calling after() from a worker fails
        # on some platforms with "main thread is not in main loop").
        self._scan_state = {"folder": folder, "status": None, "result": None, "error": None}

        def work():
            try:
                from .oracle_db import scan_for_chroma
                found = scan_for_chroma(folder, cancel=cancel, on_progress=self._on_scan_progress)
                self._scan_state["result"] = (found, cancel.is_set())
            except Exception as exc:
                self._scan_state["error"] = exc

        threading.Thread(target=work, daemon=True).start()
        self._poll_scan()

    def _on_scan_progress(self, dirs_seen, files_seen, current, already_found):
        st = getattr(self, "_scan_state", None)
        if st is not None:
            st["status"] = (dirs_seen, files_seen, current, already_found)

    def _poll_scan(self):
        st = getattr(self, "_scan_state", None)
        if not st:
            return
        status = st.get("status")
        if status and self._scan_win is not None:
            dirs_seen, files_seen, current, already_found = status
            try:
                self._scan_win.lbl.config(
                    text=(f"Looked in {dirs_seen:,} folders, checked {files_seen:,} database files, "
                          f"found {already_found}.\n{current}"))
            except (tk.TclError, AttributeError):
                pass
        if st.get("error") is not None:
            self._close_scan_progress()
            self._scan_done = True
            messagebox.showwarning("Couldn't search that folder", str(st["error"]), parent=self.root)
            return
        if st.get("result") is not None:
            found, cancelled = st["result"]
            self._finish_scan(st["folder"], found, cancelled)
            return
        self.root.after(50, self._poll_scan)

    def _show_scan_progress(self, folder, cancel):
        self._close_scan_progress()
        from .dialogs import ScanProgressDialog
        self._scan_win = ScanProgressDialog(self.root, folder, cancel)

    def _close_scan_progress(self):
        win = self._scan_win
        self._scan_win = None
        if win is not None:
            try:
                win.close()
            except (tk.TclError, AttributeError):
                pass

    def _finish_scan(self, folder, found, cancelled: bool):
        self._close_scan_progress()
        self._scan_done = True
        if cancelled:
            self.status_msg = "Folder search cancelled"
            self._paint_status()
            return
        if not found:
            messagebox.showwarning(
                "Couldn't find a database",
                f"I looked inside this folder and didn't find a Chroma database:\n{folder}\n\n"
                "Use “Open database…” to pick the .sqlite3 file yourself, or try a folder closer to where it lives.",
                parent=self.root)
            return
        if len(found) == 1:
            self.load_path(found[0].path, user=True)
            return
        choice = self._pick_database(found, folder)
        if choice:
            self.load_path(choice.path, user=True)

    def _pick_database(self, found, folder: str):
        from .dialogs import DatabasePickerDialog
        dlg = DatabasePickerDialog(self.root, found, folder)
        return dlg.choice

    def open_recent_menu(self, event=None):
        """Show the last few databases as a small menu under the Recent button."""
        recents = [p for p in self.settings.recent_databases if p]
        if not recents:
            messagebox.showinfo("Recent databases", "No databases opened yet. Use “Open database…” or "
                                "“Find database in folder…” first.", parent=self.root)
            return
        menu = tk.Menu(self.root, tearoff=0, bg=T.VOID_PANEL, fg=T.TEXT, activebackground=T.TEAL_DIM,
                       activeforeground=T.ICE, font=self.f_small)
        for path in recents:
            label = path if len(path) < 80 else "…" + path[-76:]
            menu.add_command(label=label, command=lambda p=path: self.load_path(p, user=True))
        try:
            btn = self.btn_recent
            menu.tk_popup(btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height())
        finally:
            menu.grab_release()

    def load_path(self, path: str, user: bool = True) -> bool:
        """Open `path` read-only and show it. Returns True on success. Errors become a plain-English message."""
        try:
            db = OracleDB.open(path)
        except MultipleDatabasesError as exc:
            choice = self._pick_database(exc.found, exc.folder) if user else None
            if choice:
                return self.load_path(choice.path, user=True)
            self.banner = str(exc)
            self.status_msg = "Pick one of the databases I found"
            self._paint_status()
            if self.db is None:
                self._show_empty(self.banner + "\n\n" + EMPTY_HELP)
            return False
        except OracleDbError as exc:
            self.banner = str(exc)
            self.status_msg = "Couldn't open the database"
            self._paint_status()
            if self.db is None:
                self._show_empty(self.banner + "\n\n" + EMPTY_HELP)
            if user:
                messagebox.showwarning("Can't open this database", str(exc), parent=self.root)
            return False
        except (sqlite3.Error, OSError) as exc:      # anything unexpected still gets a readable message
            self.banner = f"Something went wrong opening the database:\n{path}\n\n{exc}"
            self._paint_status()
            if user:
                messagebox.showwarning("Can't open this database", self.banner, parent=self.root)
            return False
        if self.db is not None:
            self.db.close()
        self.db = db
        self.banner = ""
        self.settings.remember_database(db.path)
        try:
            self.settings.save()
        except OSError:
            pass
        self.coll_var.set(ALL_LABEL)
        self.filter_state.clear()
        self._refresh_collections()
        self._rebuild_filter_rows()
        self._paint_pill()
        self.run_search()
        return True

    # ------------------------------------------------------------------ collections + filters
    def _collection_name(self) -> str | None:
        label = self.coll_var.get()
        return next((n for lbl, n in self.coll_labels if lbl == label), None)

    def _refresh_collections(self):
        self.coll_labels = [(ALL_LABEL, None)]
        if self.db is not None:
            cols = sorted(self.db.collections, key=lambda c: (c.name != "akashic_records", c.name))
            self.coll_labels = [(f"{ALL_LABEL} ({self.db.total_count:,})", None)] + \
                               [(f"{c.label} ({c.count:,})", c.name) for c in cols]
        if self.coll_var.get() not in [l for l, _ in self.coll_labels]:
            self.coll_var.set(self.coll_labels[0][0])
        try:
            self.cb_coll.configure(values=[l for l, _ in self.coll_labels])
        except (tk.TclError, AttributeError):
            pass

    def _on_collection(self):
        self._rebuild_filter_rows(keep_valid=True)
        self.run_search()

    def add_filter(self):
        if self.db is None:
            return
        self.filter_state.append({"key": tk.StringVar(), "op": tk.StringVar(value=OPS["is"]), "value": tk.StringVar()})
        self._rebuild_filter_rows()

    def remove_filter(self, st: dict):
        if st in self.filter_state:
            self.filter_state.remove(st)
        self._rebuild_filter_rows()
        self.run_search()

    def _rebuild_filter_rows(self, keep_valid=False):
        try:
            box = self.filters_box
        except AttributeError:
            return
        for w in box.winfo_children():
            w.destroy()
        self.filter_rows = []
        if self.db is None:
            self.filter_state.clear()
            return
        names = [k for k, _ in self.db.fields(self._collection_name())]
        for st in list(self.filter_state):
            if st["key"].get() and st["key"].get() not in names:
                st["key"].set("")
                st["value"].set("")
        for st in self.filter_state:
            self._filter_row(box, st, names)

    def _filter_row(self, box, st, names):
        row = tk.Frame(box, bg=T.VOID_PANEL)
        row.pack(fill="x", pady=(px(6), 0))
        self.label(row, "Filter").pack(side="left")
        cb_key = ttk.Combobox(row, textvariable=st["key"], values=names, state="readonly", width=22, font=self.f_body)
        cb_key.pack(side="left", padx=(px(6), px(6)))
        cb_op = ttk.Combobox(row, textvariable=st["op"], values=list(OPS.values()), state="readonly", width=9, font=self.f_body)
        cb_op.pack(side="left", padx=(0, px(6)))
        cb_val = ttk.Combobox(row, textvariable=st["value"], values=[], width=44, font=self.f_body)
        cb_val.pack(side="left", fill="x", expand=True)
        hint = self.label(row, "")
        hint.pack(side="left", padx=px(8))
        FlatButton(row, "✕", lambda s=st: self.remove_filter(s), kind="ghost", font=self.f_small, padx=8, pady=2).pack(side="left")

        def fill(reset: bool):
            key = st["key"].get()
            if not key:
                hint.config(text="Pick a field to filter on")
                cb_val.configure(values=[])
                return
            vals, distinct = self.db.field_values(key, self._collection_name())
            cb_val.configure(values=[v for v, _ in vals])
            if reset:
                st["value"].set("")
                st["op"].set(OPS["is"] if distinct <= 40 else OPS["contains"])
            hint.config(text=f"{distinct:,} different value{'s' if distinct != 1 else ''}"
                             + ("" if distinct <= len(vals) else f", showing the {len(vals)} most common"))

        cb_key.bind("<<ComboboxSelected>>", lambda e: (fill(True), self.run_search()))
        cb_op.bind("<<ComboboxSelected>>", lambda e: self.run_search())
        cb_val.bind("<<ComboboxSelected>>", lambda e: self.run_search())
        cb_val.bind("<Return>", lambda e: self.run_search())
        fill(False)
        self.filter_rows.append({"state": st, "key": cb_key, "op": cb_op, "value": cb_val, "frame": row, "hint": hint})

    def active_filters(self) -> list[Filter]:
        out = []
        for st in self.filter_state:
            key, val = st["key"].get().strip(), st["value"].get().strip()
            if key and val:
                out.append(Filter(key, val, "contains" if st["op"].get() == OPS["contains"] else "is"))
        return out

    # ------------------------------------------------------------------ searching
    def _mode(self) -> str:
        return next((k for k, v in MODE_LABELS.items() if v == self.mode_var.get()), "all")

    def _order(self) -> str:
        return next((k for k, v in ORDER_LABELS.items() if v == self.order_var.get()), "best")

    def toggle_monospace(self):
        self.settings.monospace_body = bool(self.v_mono.get())
        try:
            self.settings.save()
        except OSError:
            pass
        self._apply_body_font()

    def _apply_body_font(self):
        try:
            body_font = self.f_mono if self.settings.monospace_body else self.f_body
            self.detail.tag_configure("body", font=body_font, foreground=T.TEXT, spacing2=px(2))
            self.detail.tag_configure("empty", font=body_font, foreground=T.TEXT_MUTED)
        except (tk.TclError, AttributeError):
            pass

    def _on_query_key(self, event=None):
        """Keystroke in the search box: maybe schedule a live search after a short pause."""
        if event is not None and getattr(event, "keysym", "") in (
                "Return", "KP_Enter", "Shift_L", "Shift_R", "Control_L", "Control_R",
                "Alt_L", "Alt_R", "Up", "Down", "Left", "Right", "Tab", "Escape",
                "Home", "End", "Prior", "Next"):
            return
        token, schedule = self.live.poke(self.q_var.get())
        if not schedule:
            return
        delay = self.live.delay_ms

        def fire(t=token):
            if self.live.token_is_current(t):
                self._live_fire()
        self.root.after(delay, fire)

    def _live_fire(self):
        """Run a live search off the UI thread; ignore the result if a newer search has started.

        A fresh read-only connection is opened in the worker (SQLite connections are not shared
        across threads). The worker only writes a result dict; the main loop polls it, because
        calling Tk's after() from a worker is not safe.
        """
        if self.db is None:
            return
        path = self.db.path
        expected = self.db
        seq = self.live.begin()
        query = self.q_var.get()
        collection = self._collection_name()
        filters = self.active_filters()
        mode, order = self._mode(), self._order()
        limit = self.settings.page_size
        holder = {"done": False}

        def work():
            t0 = time.perf_counter()
            try:
                local = OracleDB.open(path)
                try:
                    holder["page"] = local.search(query, collection, filters, mode, order, 0, limit)
                finally:
                    local.close()
            except (sqlite3.Error, OSError, OracleDbError) as exc:
                holder["err"] = exc
            holder["ms"] = (time.perf_counter() - t0) * 1000
            holder["done"] = True

        threading.Thread(target=work, daemon=True).start()

        def poll():
            if not self.live.is_current(seq) or self.db is not expected:
                return
            if not holder["done"]:
                try:
                    self.root.after(20, poll)
                except (tk.TclError, RuntimeError):
                    pass
                return
            if "err" in holder:
                self.status_msg = f"The search failed: {holder['err']}"
                self._paint_status()
                return
            self._apply_search(holder["page"], holder["ms"])
        self.root.after(20, poll)

    def _focus_search(self):
        try:
            self.q_entry.focus_set()
            self.q_entry.selection_range(0, "end")
        except (tk.TclError, AttributeError):
            pass
        return "break"

    def clear_search(self):
        self.q_var.set("")
        self.filter_state.clear()
        self._rebuild_filter_rows()
        self.run_search()

    def run_search(self, offset: int = 0):
        if self.db is None:
            self.open_database()
            return
        seq = self.live.begin()    # also cancels a pending live search
        t0 = time.perf_counter()
        try:
            page = self.db.search(self.q_var.get(), self._collection_name(), self.active_filters(), self._mode(),
                                  self._order(), offset, self.settings.page_size)
        except sqlite3.Error as exc:
            self.status_msg = f"The search failed: {exc}"
            self._paint_status()
            return
        ms = (time.perf_counter() - t0) * 1000
        if not self.live.is_current(seq):
            return
        self._apply_search(page, ms)

    def _apply_search(self, page, ms: float):
        self.page, self.terms, self.sel = page, page.terms, None
        self.render_results(page)
        coll = self._collection_name()
        where = FRIENDLY.get(coll, coll) if coll else "all collections"
        what = f"for “{self.q_var.get().strip()}”" if page.terms else ("with these filters" if self.active_filters() else "")
        verb = "match" if (page.terms or self.active_filters()) else "chunk"
        self.status_msg = (f"{page.total:,} {verb}{'' if page.total == 1 else ('es' if verb == 'match' else 's')} in {where} "
                           f"{what}".rstrip() + f"  ·  {ms:.0f} ms" + (f"  ·  {page.note}" if page.note else ""))
        self._paint_status()

    def go_page(self, delta: int):
        if self.page is None:
            return "break"
        if delta > 0 and self.page.has_next:
            self.run_search(self.page.offset + self.page.limit)
        elif delta < 0 and self.page.has_prev:
            self.run_search(max(0, self.page.offset - self.page.limit))
        return "break"

    # ------------------------------------------------------------------ results list
    def _show_empty(self, text: str):
        try:
            r = self.results
        except AttributeError:
            return
        r.configure(state="normal")
        r.delete("1.0", "end")
        r.insert("end", text, "empty")
        r.configure(state="disabled")
        self._hit_starts, self._hit_ends = [], []
        self.pager_lbl.config(text="")
        self.btn_prev.set_enabled(False)
        self.btn_next.set_enabled(False)

    def render_results(self, page: SearchPage, keep_sel=False):
        r = self.results
        if not page.hits:
            filters = bool(self.active_filters())
            msg = ("No matches.\n\nTry fewer words, a shorter part of a word, “any word” instead of “all words”"
                   + (", or loosen a filter." if filters else ".")) if (page.terms or filters) else \
                  "This collection has nothing to show."
            self._show_empty(msg)
            self.pager_lbl.config(text="0 results")
            self.show_detail()
            return
        r.configure(state="normal")
        r.delete("1.0", "end")
        self._hit_starts, self._hit_ends = [], []
        for i, hit in enumerate(page.hits):
            d = describe(hit)
            start_line = int(r.index("end-1c").split(".")[0])
            r.insert("end", f"{page.offset + i + 1}.  {d.title}\n", "head")
            r.insert("end", d.subtitle + "\n", "meta")
            snip, spans = make_snippet(hit.document, page.terms)
            base = r.index("end-1c")
            r.insert("end", snip + "\n", "snip")
            for s, e in spans:
                r.tag_add("hl", f"{base}+{s}c", f"{base}+{e}c")
            self._hit_starts.append(start_line)
            self._hit_ends.append(int(r.index("end-1c").split(".")[0]))
        r.configure(state="disabled")
        self.pager_lbl.config(text=f"{page.first:,}–{page.last:,} of {page.total:,}")
        self.btn_prev.set_enabled(page.has_prev)
        self.btn_next.set_enabled(page.has_next)
        if keep_sel and self.sel is not None and self.sel < len(page.hits):
            self.select(self.sel, scroll=False)
        else:
            self.select(0, scroll=False)
        r.yview_moveto(0)

    def _on_result_click(self, event):
        self.results.focus_set()
        if not self._hit_starts:
            return "break"
        line = int(self.results.index(f"@{event.x},{event.y}").split(".")[0])
        i = bisect.bisect_right(self._hit_starts, line) - 1
        if 0 <= i < len(self._hit_starts):
            self.select(i)
        return "break"

    def _step_sel(self, delta: int):
        if self.page and self.page.hits:
            cur = self.sel if self.sel is not None else (-1 if delta > 0 else len(self.page.hits))
            self.select(min(len(self.page.hits) - 1, max(0, cur + delta)))
        return "break"

    def select(self, i: int, scroll: bool = True):
        if not self.page or not (0 <= i < len(self.page.hits)):
            return
        self.sel = i
        r = self.results
        r.tag_remove("picked", "1.0", "end")
        r.tag_add("picked", f"{self._hit_starts[i]}.0", f"{self._hit_ends[i]}.0")
        r.tag_raise("picked")
        r.tag_raise("hl")
        if scroll:
            r.see(f"{self._hit_starts[i]}.0")
            r.see(f"{self._hit_ends[i]}.0")
        self.show_detail()

    # ------------------------------------------------------------------ detail pane
    def current_hit(self) -> Hit | None:
        if self.page and self.sel is not None and 0 <= self.sel < len(self.page.hits):
            return self.page.hits[self.sel]
        return None

    def show_detail(self):
        try:
            d, m = self.detail, self.meta
        except AttributeError:
            return
        hit = self.current_hit()
        for w in (d, m):
            w.configure(state="normal")
            w.delete("1.0", "end")
        if hit is None:
            d.insert("end", "Select a result to read the whole chunk here.", "empty")
        else:
            info = describe(hit)
            d.insert("end", info.title + "\n", "title")
            d.insert("end", info.subtitle + "\n", "sub")
            base = d.index("end-1c")
            d.insert("end", hit.document.strip() or "(this chunk has no text)", "body")
            for s, e in highlight_spans(hit.document.strip(), self.terms):
                d.tag_add("hl", f"{base}+{s}c", f"{base}+{e}c")
            m.insert("end", "ALL FIELDS\n", "head")
            rows = [("collection", hit.collection), ("chroma id", hit.embedding_id)] + ordered_fields(hit.metadata)
            for k, v in rows:
                m.insert("end", f"{k}\t", ("key", "line"))
                m.insert("end", f"{v}\n", ("val", "line"))
        for w in (d, m):
            w.configure(state="disabled")
        d.yview_moveto(0)
        m.yview_moveto(0)
        has = hit is not None
        for b in (self.btn_copy_text, self.btn_copy_all):
            b.set_enabled(has)
        self.btn_copy_path.set_enabled(has and bool(describe(hit).path))

    def _copy(self, text: str, what: str):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update_idletasks()
        self.copy_lbl.config(text=f"Copied {what}")
        self.root.after(2500, lambda: self._clear_copy_label())

    def _clear_copy_label(self):
        try:
            self.copy_lbl.config(text="")
        except tk.TclError:
            pass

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

    # ------------------------------------------------------------------ pill / status
    def _paint_pill(self):
        try:
            if self.db is None:
                self.pill.show("No database open", False)
                self.path_lbl.config(text="Use “Open database…” or “Find database in folder…”")
            elif self.db.maybe_stale:
                self.pill.show("Read-only snapshot", False)
                self.path_lbl.config(text=f"{self.db.path}  ·  the file was in use, so this is a snapshot: "
                                          "the very latest changes may not show")
            else:
                self.pill.show(f"Read-only  ·  {self.db.total_count:,} chunks", True)
                self.path_lbl.config(text=self.db.path)
        except (tk.TclError, AttributeError):
            pass

    def _paint_status(self):
        try:
            self.status_lbl.config(text=self.status_msg)
        except (tk.TclError, AttributeError):
            pass

    # ------------------------------------------------------------------ settings, about, updates
    def open_settings(self):
        if getattr(self, "_settings_win", None) is not None:
            try:
                if self._settings_win.win.winfo_exists():
                    self._settings_win.win.lift()
                    return
            except tk.TclError:
                pass
        self._settings_win = SettingsDialog(self)
        return self._settings_win

    def open_about(self):
        return AboutDialog(self)

    def apply_settings(self, new: Settings):
        """Validate, persist, then re-skin: new theme, fonts, scale. The UI is rebuilt; nothing typed is lost."""
        old_factor = self.factor
        want_db = new.database_path
        reopen = bool(want_db) and (self.db is None or os.path.normcase(want_db) != os.path.normcase(self.db.path))
        if reopen and self.db is not None:
            new.database_path = self.db.path     # only becomes the saved path once it has really opened
        self.settings = new
        self.live.enabled = bool(new.live_search)
        new.save()
        new.apply_theme()
        self.factor = scaling.resolve(self.root, new.ui_scale)
        scaling.apply_to_tk(self.root, self.factor)
        self._fonts()
        self._styles()
        self.root.configure(bg=T.VOID)
        keep_page = self.page
        self._build_shell()
        self._place_window(first=False, old_factor=old_factor)
        style_titlebar(self.root, T.is_dark(T.VOID))
        if keep_page is not None and not reopen:
            # page size may have changed: run the same search again
            if keep_page.limit != new.page_size:
                self.run_search()
        if reopen:
            self.load_path(want_db, user=True)

    def check_updates_manual(self):
        self.check_updates(manual=True)

    def check_updates(self, manual: bool):
        if self._checking:
            return
        self._checking = True
        if manual:
            self.status_msg = "Checking GitHub for a newer version…"
            self._paint_status()

        def work():
            res = updates.check_latest()
            try:
                self.root.after(0, lambda: self._on_update_result(res, manual))
            except (tk.TclError, RuntimeError):
                pass
        threading.Thread(target=work, daemon=True).start()

    def _open_release_page(self):
        if self.update_result and self.update_result.update_available:
            webbrowser.open(self.update_result.url)

    def _paint_update_label(self):
        r = self.update_result
        text = f"Update available: {r.latest.lstrip('vV')}  ·  open release page" if r and r.update_available else ""
        try:
            self.update_lbl.config(text=text)
        except (tk.TclError, AttributeError):
            pass

    def _on_update_result(self, res: updates.UpdateResult, manual: bool):
        self._checking = False
        self.update_result = res
        self._paint_update_label()
        if self.status_msg.startswith("Checking GitHub"):
            self.status_msg = "Ready"
            self._paint_status()
        if not manual:
            return
        parent = self.root.grab_current() or self.root
        if res.update_available:
            if messagebox.askyesno("Update available", f"{res.message}\n\nOpen the release page in your browser?", parent=parent):
                webbrowser.open(res.url)
        elif res.status == updates.ERROR:
            messagebox.showwarning("Check for updates", res.message, parent=parent)
        else:
            messagebox.showinfo("Check for updates", res.message, parent=parent)

    def on_close(self):
        if self.settings.remember_window:
            try:
                zoomed = self.root.state() == "zoomed"
                s = self.settings
                s.window_zoomed = zoomed
                if not zoomed:
                    s.window_geometry = self.root.geometry()
                s.save()
            except (tk.TclError, OSError):
                pass
        if self.db is not None:
            self.db.close()
        self.root.destroy()


def main():
    scaling.make_dpi_aware()        # must happen before the first Tk() so Windows doesn't bitmap-scale us
    root = tk.Tk()
    App(root)
    root.mainloop()
