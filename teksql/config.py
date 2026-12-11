"""Tiny local JSON config (last database, recent databases, behaviour settings). No network and no telemetry of any kind.

The file never goes beside the app: TekSQL is often kept in a protected folder (C:\\TekTribe\\Tools), and a viewer
should not write anything there. It lives in %APPDATA%\\TekTribe\\TekSQL, next to appearance.json (the look).

Upgrading from TekTribe Oracle Viewer: while TekSQL has no config of its own yet, it reads the old one
(%APPDATA%\\TekTribe\\OracleViewer\\config.json), so the last database and the recent list carry over. The old file is
only ever read, never changed or deleted; the first save writes TekSQL's own file and the old one is not read again.
"""
from __future__ import annotations

import json
import os
import sys


def app_dir() -> str:
    """Folder of the .exe when frozen, else the project folder."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _base() -> str:
    return os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")


def config_path() -> str:
    override = os.environ.get("TEKSQL_CONFIG")
    if override:
        return override
    return os.path.join(_base(), "TekTribe", "TekSQL", "config.json")


def config_dir() -> str:
    return os.path.dirname(config_path())


def legacy_config_path() -> str:
    """Where TekTribe Oracle Viewer 0.1 kept its settings (read once, never written). "" = none."""
    override = os.environ.get("TEKSQL_LEGACY_CONFIG")
    if override is not None:
        return override
    return os.path.join(_base(), "TekTribe", "OracleViewer", "config.json")


def _read(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def has_own_config() -> bool:
    return os.path.exists(config_path())


def legacy() -> dict:
    """The old Oracle Viewer config, or {} (missing, broken, or TekSQL already has its own)."""
    path = legacy_config_path()
    return _read(path) if path and not has_own_config() else {}


def load() -> dict:
    if has_own_config():
        return _read(config_path())
    return legacy()


def update(**values) -> None:
    data = load()
    data.update(values)
    path = config_path()
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    os.replace(tmp, path)
