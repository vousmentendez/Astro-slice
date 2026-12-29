from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from astroslice.paths import resource_path
from astroslice.theme import DARK_STYLESHEET
from astroslice.ui.main_window import MainWindow
from astroslice.ui.welcome_dialog import WelcomeLayoutDialog


def main() -> int:
    # Ensure Windows Taskbar displays our custom AstroSlice icon instead of Python's icon
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "vousmentendez.AstroSlice.1"
            )
        except Exception:
            pass

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("AstroSlice")
    app.setStyle("Fusion")
    app.setStyleSheet(DARK_STYLESHEET)

    icon_ico = resource_path("assets/icon.ico")
    if icon_ico.exists():
        app.setWindowIcon(QIcon(str(icon_ico)))

    window = MainWindow()
    window.showMaximized()

    # Show startup layout picker (5 core layouts + 3-language notice)
    welcome = WelcomeLayoutDialog(window)
    if welcome.exec():
        if welcome.language_changed:
            window.sync_language_from_i18n()
        window.set_initial_mode(welcome.chosen_mode)
    elif welcome.language_changed:
        window.sync_language_from_i18n()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
