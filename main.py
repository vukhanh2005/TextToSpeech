from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow
from utils.logging_config import configure_logging
from utils.paths import ensure_runtime_directories


def main() -> int:
    ensure_runtime_directories()
    configure_logging()

    app = QApplication(sys.argv)
    app.setApplicationName("Text to Speech")
    app.setOrganizationName("Personal")
    app.setStyle("Fusion")

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

