"""Application bootstrap."""
from __future__ import annotations

import gc
import sys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from .config import APP_NAME, ensure_config_dir
from .state import AppState
from .ui import theme
from .ui.main_window import MainWindow


def build_icon() -> QIcon:
    """Three-bar mark on a rounded tile, drawn at a few useful sizes."""
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing, True)

        rect = QRectF(0, 0, size, size)
        tile = QLinearGradient(rect.topLeft(), rect.bottomRight())
        tile.setColorAt(0.0, QColor("#101416"))
        tile.setColorAt(1.0, QColor("#000000"))
        painter.setPen(Qt.NoPen)
        painter.setBrush(tile)
        painter.drawRoundedRect(rect, size * 0.22, size * 0.22)

        unit = size / 16.0
        centre_y = size / 2.0
        for i, (height, colour) in enumerate(
            ((9.0, theme.ACCENT), (5.5, QColor(242, 246, 247, 160)),
             (7.2, QColor(242, 246, 247, 210)))
        ):
            bar_h = height * unit
            painter.setBrush(colour)
            painter.drawRoundedRect(
                QRectF(
                    (4.0 + i * 3.0) * unit,
                    centre_y - bar_h / 2.0,
                    1.7 * unit,
                    bar_h,
                ),
                0.85 * unit,
                0.85 * unit,
            )
        painter.end()
        icon.addPixmap(pixmap)
    return icon


def main(argv: list[str] | None = None) -> int:
    ensure_config_dir()

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("Aura Audio")
    app.setStyleSheet(theme.STYLESHEET)
    app.setWindowIcon(build_icon())

    state = AppState()
    window = MainWindow(state)
    window.show()

    if state.settings.get("auto_start"):
        state.start_engine()

    # Everything built so far is long-lived. Freezing it keeps the
    # collector from rescanning it and stalling the audio callback, which
    # shares the GIL with this thread.
    gc.collect()
    gc.freeze()
    gc.set_threshold(50_000, 50, 50)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
