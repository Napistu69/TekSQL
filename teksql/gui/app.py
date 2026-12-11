"""Start TekSQL: the Qt application, the glass look (appearance.json) and the main window."""
from __future__ import annotations

import os
import sys

from PySide6.QtWidgets import QApplication

from .. import APP_NAME, APP_USER_MODEL_ID, APP_VERSION, config
from ..settings import legacy_look
from .theme import APPEARANCE_FILE, Appearance
from .theme.manager import install
from .theme.wheel import install_wheel_router


def set_windows_app_id() -> None:
    """Tell Windows this process is TekSQL, so the taskbar shows TekSQL's own icon."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:  # noqa: BLE001  (cosmetic only)
        pass


def hand_over_legacy_look(settings_dir: str) -> bool:
    """First run after Oracle Viewer 0.1: copy its font, text size and UI scale into TekSQL's appearance.json.
    Only when TekSQL has no look of its own yet; the old file is only read. Returns True if it wrote one."""
    path = os.path.join(settings_dir, APPEARANCE_FILE)
    if os.path.exists(path):
        return False
    look = legacy_look()
    if not look:
        return False
    try:
        Appearance.from_dict(look).save(path)
    except OSError:
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    set_windows_app_id()
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("TekTribe")
    app.setStyle("Fusion")
    from PySide6.QtGui import QIcon
    from .window import TekSQLWindow, asset_path
    app.setWindowIcon(QIcon(asset_path("icon.png")))
    hand_over_legacy_look(config.config_dir())
    install(config.config_dir())          # appearance.json lives next to TekSQL's config.json
    install_wheel_router()
    win = TekSQLWindow()
    if win.settings.window_zoomed and win.settings.remember_window:
        win.showMaximized()
    else:
        win.show()
    return app.exec()
