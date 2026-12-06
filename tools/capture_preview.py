"""Render screenshots of the real GUI. Needs a display: on Linux run it as  xvfb-run -a python tools/capture_preview.py

    python tools/capture_preview.py fixture  OUTDIR            # invented sample data (safe to publish)
    python tools/capture_preview.py database PATH OUTDIR QUERY # a real database (keep these private!)
"""
import os
import sys
import tempfile
import tkinter as tk

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tests"))

from PIL import ImageGrab  # noqa: E402

from oracle_viewer import scaling  # noqa: E402
from oracle_viewer.gui import App  # noqa: E402
from oracle_viewer.settings import Settings  # noqa: E402


def grab(win, path):
    win.update()
    x, y, w, h = win.winfo_rootx(), win.winfo_rooty(), win.winfo_width(), win.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h), xdisplay=os.environ.get("DISPLAY")).save(path, optimize=True)
    print("saved", path, f"{w}x{h}")


def shoot(db_path, outdir, query, tag, extra=True, scale=100, size="1240x800", mono=False):
    os.makedirs(outdir, exist_ok=True)
    for theme_name in ("emerald", "light"):
        root = tk.Tk()
        root.geometry("+30+30")
        s = Settings()
        s.theme, s.ui_scale, s.remember_window = theme_name, scale, False
        s.monospace_body = bool(mono)
        s.database_path = db_path
        app = App(root, s, autoload=False)
        app.load_path(db_path, user=False)
        app.q_var.set(query)
        app.run_search()
        root.geometry(f"{size}+30+30")
        root.update()
        if mono and app.page:
            for i, hit in enumerate(app.page.hits):
                if "Gate" in (hit.document or "") or "+--------+" in (hit.document or ""):
                    app.sel = i
                    app.show_detail()
                    break
            root.update()
        name = "dark" if theme_name == "emerald" else "light"
        grab(root, os.path.join(outdir, f"{tag}-{name}-search.png"))
        if extra and theme_name == "emerald":
            app.add_filter()
            st = app.filter_state[0]
            st["key"].set("status")
            app._rebuild_filter_rows()
            vals, _ = app.db.field_values("status")
            st["value"].set(vals[0][0] if vals else "")
            app.run_search()
            root.update()
            grab(root, os.path.join(outdir, f"{tag}-dark-filter.png"))
            dlg = app.open_settings()
            dlg.win.update()
            grab(dlg.win, os.path.join(outdir, f"{tag}-dark-settings.png"))
            dlg.cancel()
            about = app.open_about()
            about.win.update()
            grab(about.win, os.path.join(outdir, f"{tag}-dark-about.png"))
            about.win.destroy()
        root.destroy()


def main():
    os.environ.setdefault("TEKTRIBE_ORACLE_VIEWER_CONFIG", os.path.join(tempfile.mkdtemp(prefix="ov-cap-"), "config.json"))
    scaling.make_dpi_aware()
    mode = sys.argv[1]
    if mode == "fixture":
        from make_fixture import build
        outdir = sys.argv[2]
        db = os.path.join(tempfile.mkdtemp(prefix="ov-fix-"), "chroma.sqlite3")
        build(db)
        shoot(db, outdir, "lantern", "fixture")
        shoot(db, outdir, "Hearth", "fixture-mono", extra=False, scale=100, size="1240x800", mono=True)
        if len(sys.argv) > 3 and sys.argv[3] == "4k":      # run under a 3840x2160 display: Auto picks 150%
            shoot(db, outdir, "lantern", "fixture-4k", extra=False, scale=0, size="1800x1100")
    elif mode == "database":
        shoot(sys.argv[2], sys.argv[3], sys.argv[4], "mirror")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
