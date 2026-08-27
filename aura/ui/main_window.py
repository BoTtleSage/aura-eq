"""Frameless main window: backdrop, title bar, page stack and meter loop."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QCursor,
    QKeySequence,
    QPainter,
    QPen,
    QRadialGradient,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..state import AppState
from . import theme
from .pages.devices_page import DevicesPage
from .pages.equalizer_page import EqualizerPage
from .pages.home_page import HomePage
from .widgets.nav import NavBar

RESIZE_MARGIN = 6
METER_INTERVAL_MS = 33

_CURSORS = {
    Qt.LeftEdge: Qt.SizeHorCursor,
    Qt.RightEdge: Qt.SizeHorCursor,
    Qt.TopEdge: Qt.SizeVerCursor,
    Qt.BottomEdge: Qt.SizeVerCursor,
    Qt.LeftEdge | Qt.TopEdge: Qt.SizeFDiagCursor,
    Qt.RightEdge | Qt.BottomEdge: Qt.SizeFDiagCursor,
    Qt.RightEdge | Qt.TopEdge: Qt.SizeBDiagCursor,
    Qt.LeftEdge | Qt.BottomEdge: Qt.SizeBDiagCursor,
}


class MainWindow(QMainWindow):
    def __init__(self, state: AppState) -> None:
        super().__init__()
        self.state = state
        self._cursor_overridden = False
        self.tray = None
        # Set only by an explicit Quit; a plain close hides to the tray.
        self._quitting = False

        self.setWindowTitle("Aura EQ")
        self.setWindowFlag(Qt.FramelessWindowHint, True)
        self.setMinimumSize(1080, 700)
        self.resize(1348, 812)

        root = QWidget()
        root.setObjectName("Root")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.nav = NavBar()
        layout.addWidget(self.nav)

        self.stack = QStackedWidget()
        self.home = HomePage(state)
        self.devices = DevicesPage(state)
        self.equalizer = EqualizerPage(state)
        for page in (self.home, self.devices, self.equalizer):
            self.stack.addWidget(page)
        layout.addWidget(self.stack, 1)

        self.setCentralWidget(root)

        self._pages = {"home": self.home, "devices": self.devices,
                       "equalizer": self.equalizer}
        self._connect()
        self._install_shortcuts()

        self._sync_accent()
        self.show_page(state.settings.get("page", "equalizer"))

        self._timer = QTimer(self)
        self._timer.setInterval(METER_INTERVAL_MS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

        QApplication.instance().installEventFilter(self)

    # ---------------------------------------------------------------- wiring
    def _connect(self) -> None:
        self.nav.pageSelected.connect(self.show_page)
        self.nav.minimizeRequested.connect(self.showMinimized)
        self.nav.maximizeRequested.connect(self._toggle_maximised)
        self.nav.closeRequested.connect(self.close)
        self.nav.doubleClicked.connect(self._toggle_maximised)
        self.nav.dragStarted.connect(self._begin_move)
        self.state.errorRaised.connect(self._show_error)
        self.state.presetChanged.connect(self._sync_accent)

    def _install_shortcuts(self) -> None:
        for index, key in enumerate(("home", "devices", "equalizer")):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{index + 1}"), self)
            shortcut.activated.connect(lambda k=key: self.show_page(k))
        power = QShortcut(QKeySequence("Ctrl+Space"), self)
        power.activated.connect(self.home._toggle_engine)

    def _sync_accent(self) -> None:
        """Repaint the app in the active preset's accent palette."""
        scheme = getattr(self.state.preset, "accent", "cyan")
        if not theme.apply_scheme(scheme):
            return
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(theme.STYLESHEET)
        # Cached renders and icons baked the old accent in.
        self.equalizer.eq.invalidate_curve()
        self.home.refresh_accent()
        for widget in self.findChildren(QWidget):
            widget.update()
        self.update()

    def show_page(self, key: str) -> None:
        page = self._pages.get(key)
        if page is None:
            return
        self.stack.setCurrentWidget(page)
        self.nav.set_active(key)
        self.state.settings["page"] = key
        if key == "home":
            self.home.refresh()
        elif key == "devices":
            self.devices.reload()

    # ----------------------------------------------------------------- ticks
    def _tick(self) -> None:
        if not self.isVisible():
            # Hidden in the tray: the engine runs on, but there is no
            # point spending paint time or GIL on meters nobody sees.
            error = self.state.engine.pop_error()
            if error:
                self._show_error(error)
            return
        error = self.state.engine.pop_error()
        if error:
            self._show_error(error)

        snapshot = self.state.chain.snapshot()
        samplerate = self.state.engine.samplerate or 48000.0
        current = self.stack.currentWidget()
        if hasattr(current, "update_meters"):
            current.update_meters(snapshot, samplerate)

    def _show_error(self, message: str) -> None:
        # A modal box at sign-in would defeat the point of a silent
        # start, so while hidden the tray carries the message instead.
        if not self.isVisible() and self.tray is not None and self.tray.isVisible():
            self.tray.showMessage(
                "Aura EQ", message.splitlines()[0], self.tray.icon(), 6000
            )
            return
        QMessageBox.warning(self, "Aura EQ", message)

    # ------------------------------------------------------ window behaviour
    def _toggle_maximised(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self.nav.set_maximized(self.isMaximized())

    def _begin_move(self, event) -> None:
        handle = self.windowHandle()
        if handle is not None and not self.isMaximized():
            handle.startSystemMove()

    def _edges_at(self, pos: QPoint):
        if self.isMaximized():
            return None
        edges = 0
        if pos.x() <= RESIZE_MARGIN:
            edges |= Qt.LeftEdge
        elif pos.x() >= self.width() - RESIZE_MARGIN:
            edges |= Qt.RightEdge
        if pos.y() <= RESIZE_MARGIN:
            edges |= Qt.TopEdge
        elif pos.y() >= self.height() - RESIZE_MARGIN:
            edges |= Qt.BottomEdge
        return edges or None

    def eventFilter(self, obj, event):  # noqa: N802
        # Children cover the window's own surface, so edge detection for the
        # frameless resize grips has to happen at application level.
        if not isinstance(obj, QWidget) or obj.window() is not self:
            return super().eventFilter(obj, event)

        kind = event.type()
        if kind == QEvent.MouseMove and not (event.buttons() & Qt.LeftButton):
            edges = self._edges_at(self.mapFromGlobal(event.globalPosition().toPoint()))
            self._apply_edge_cursor(edges)
        elif kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            edges = self._edges_at(self.mapFromGlobal(event.globalPosition().toPoint()))
            if edges is not None:
                handle = self.windowHandle()
                if handle is not None:
                    handle.startSystemResize(Qt.Edges(edges))
                    return True
        elif kind == QEvent.Leave:
            self._apply_edge_cursor(None)
        return super().eventFilter(obj, event)

    def _apply_edge_cursor(self, edges) -> None:
        if edges is None:
            if self._cursor_overridden:
                QApplication.restoreOverrideCursor()
                self._cursor_overridden = False
            return
        shape = _CURSORS.get(Qt.Edges(edges), Qt.ArrowCursor)
        if self._cursor_overridden:
            QApplication.changeOverrideCursor(QCursor(shape))
        else:
            QApplication.setOverrideCursor(QCursor(shape))
            self._cursor_overridden = True

    def changeEvent(self, event) -> None:  # noqa: N802
        if event.type() == QEvent.WindowStateChange:
            self.nav.set_maximized(self.isMaximized())
        super().changeEvent(event)

    def attach_tray(self, tray) -> None:
        self.tray = tray

    def quit_app(self) -> None:
        """Real exit, as opposed to closing the window to the tray."""
        self._quitting = True
        self.close()

    def show_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:  # noqa: N802
        hide_instead = (
            not self._quitting
            and self.tray is not None
            and self.tray.isVisible()
            and bool(self.state.settings.get("close_to_tray", True))
        )
        if hide_instead:
            event.ignore()
            self.hide()
            self._apply_edge_cursor(None)
            if not self.state.settings.get("tray_notified"):
                self.state.settings["tray_notified"] = True
                self.state._schedule_save()
                self.tray.notify_hidden()
            return

        self._timer.stop()
        self._apply_edge_cursor(None)
        QApplication.instance().removeEventFilter(self)
        self.state.shutdown()
        super().closeEvent(event)

    # --------------------------------------------------------------- backdrop
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect())

        # True black canvas: on an OLED panel these pixels are simply off.
        painter.fillRect(rect, theme.BG_BASE)

        # A single restrained bloom keeps the page from feeling like a void.
        # Alpha is deliberately tiny -- anything stronger lights the panel.
        bloom = QRadialGradient(
            rect.left() + rect.width() * 0.5,
            rect.top() - rect.height() * 0.12,
            max(rect.width(), rect.height()) * 0.72,
        )
        bloom.setColorAt(0.0, theme.glow(theme.ACCENT, 26))
        bloom.setColorAt(0.45, theme.glow(theme.ACCENT, 8))
        bloom.setColorAt(1.0, theme.glow(theme.ACCENT, 0))
        painter.fillRect(rect, bloom)

        # Hairline frame so the window reads as an object against the desktop.
        painter.setPen(QPen(theme.LINE_SOFT, 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))
        painter.end()
