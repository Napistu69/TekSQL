"""Entry point: python app.py  (also the PyInstaller entry script).

python app.py --diagnose [report.json] [--db PATH]   opens the database read-only, prints (or writes) a short
                                                     report of what it found, then exits. No GUI.
"""
import json
import sys


def diagnose(out_path=None, db_path=None):
    from oracle_viewer import APP_VERSION, config
    from oracle_viewer.oracle_db import OracleDB, OracleDbError
    from oracle_viewer.settings import Settings

    s = Settings.load()
    path = db_path or s.database_path
    report = {"version": APP_VERSION, "frozen": bool(getattr(sys, "frozen", False)),
              "meipass": getattr(sys, "_MEIPASS", None), "config_path": config.config_path(), "database": path or None}
    if path:
        try:
            db = OracleDB.open(path)
            report.update(opened=True, snapshot=db.immutable, full_text_index=db.fts_ok,
                          collections={c.name: c.count for c in db.collections})
            db.close()
        except OracleDbError as exc:
            report.update(opened=False, problem=str(exc))
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        print(text)


if __name__ == "__main__":
    if "--diagnose" in sys.argv:
        args = sys.argv[1:]
        db = None
        if "--db" in args:
            j = args.index("--db")
            db = args[j + 1] if len(args) > j + 1 else None
            del args[j:j + 2]
        i = args.index("--diagnose")
        diagnose(args[i + 1] if len(args) > i + 1 else None, db)
    else:
        from oracle_viewer.gui import main
        main()
