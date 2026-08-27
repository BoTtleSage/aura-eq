"""Application bootstrap.

Runs as a tray-resident app: closing the window hides it and processing
carries on.  ``--tray`` starts with no window at all, which is what the
login entry uses.
"""
from __future__ import annotations

import gc
import sys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from .config import APP_NAME, ensure_config_dir
from .state import AppState
from .ui import theme
from .ui.main_window import MainWindow
from .ui.tray import TrayIcon

SERVER_NAME = "AuraEQ.SingleInstance"
TRAY_FLAGS = {"--tray", "--minimized", "--silent", "/tray"}

ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def build_icon() -> QIcon:
    """Three-bar mark on a rounded tile, drawn at a few useful sizes."""
    icon = QIcon()
    for size in ICON_SIZES:
        icon.addPixmap(build_icon_pixmap(size))
    return icon


def build_icon_pixmap(size: int) -> QPixmap:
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
        ((9.0, QColor("#22d3ee")), (5.5, QColor(242, 246, 247, 160)),
         (7.2, QColor(242, 246, 247, 210)))
    ):
        bar_h = height * unit
        painter.setBrush(colour)
        painter.drawRoundedRect(
            QRectF((4.0 + i * 3.0) * unit, centre_y - bar_h / 2.0,
                   1.7 * unit, bar_h),
            0.85 * unit, 0.85 * unit,
        )
    painter.end()
    return pixmap


def _activate_running_instance() -> bool:
    """Hand off to an instance that is already running, if there is one."""
    socket = QLocalSocket()
    socket.connectToServer(SERVER_NAME)
    if not socket.waitForConnected(400):
        return False
    socket.write(b"show")
    socket.waitForBytesWritten(400)
    socket.disconnectFromServer()
    return True


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    tray_mode = any(arg.lower() in TRAY_FLAGS for arg in argv[1:])

    ensure_config_dir()
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("Aura Audio")
    app.setStyleSheet(theme.STYLESHEET)

    icon = build_icon()
    app.setWindowIcon(icon)

    # A second launch should surface the running one, not start a rival
    # engine fighting for the same endpoints.
    if _activate_running_instance():
        return 0

    QLocalServer.removeServer(SERVER_NAME)
    server = QLocalServer()
    server.listen(SERVER_NAME)

    # Hiding the window must not end the process -- the tray icon owns the
    # app's lifetime from here on.
    app.setQuitOnLastWindowClosed(False)

    state = AppState()
    window = MainWindow(state)

    tray_available = QSystemTrayIcon.isSystemTrayAvailable()
    tray = None
    if tray_available:
        tray = TrayIcon(state, icon)
        tray.showRequested.connect(window.show_window)
        tray.quitRequested.connect(lambda: _quit(app, window, tray))
        tray.show()
        window.attach_tray(tray)
    elif tray_mode:
        QMessageBox.warning(
            None,
            APP_NAME,
            "No system tray is available, so Aura EQ cannot run hidden. "
            "Opening the window instead.",
        )
        tray_mode = False

    server.newConnection.connect(
        lambda: _on_second_launch(server, window)
    )

    if not tray_mode:
        window.show()

    if state.settings.get("auto_start", True):
        state.start_engine()

    # Everything built so far is long-lived. Freezing it keeps the
    # collector from rescanning it and stalling the audio callback, which
    # shares the GIL with this thread.
    gc.collect()
    gc.freeze()
    gc.set_threshold(50_000, 50, 50)

    return app.exec()


def _on_second_launch(server: QLocalServer, window: MainWindow) -> None:
    connection = server.nextPendingConnection()
    if connection is not None:
        connection.readyRead.connect(connection.deleteLater)
    window.show_window()


def _quit(app: QApplication, window: MainWindow, tray: TrayIcon | None) -> None:
    if tray is not None:
        tray.hide()
    window.quit_app()
    app.quit()


if __name__ == "__main__":
    raise SystemExit(main())
