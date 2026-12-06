"""Start the desktop app or dispatch an extraction worker."""
from pathlib import Path
import sys


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--collect-job":
        from ..extraction.desktop_worker import run

        return run(Path(sys.argv[2]))
    if len(sys.argv) == 3 and sys.argv[1] == "--game-assets-job":
        from ..media.game_asset_worker import run
        from ..paths import application_root

        return run(application_root(), Path(sys.argv[2]))

    from PySide6.QtWidgets import QApplication

    from ..media.spine_preview import register_spine_scheme
    from ..paths import application_root
    from .main_window import MainWindow

    register_spine_scheme()
    app = QApplication(sys.argv)
    app.setApplicationName("NikkeAPS")
    window = MainWindow(application_root())
    window.show()
    return app.exec()
