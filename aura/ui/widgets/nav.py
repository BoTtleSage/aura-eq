"""Title bar: brand mark, page tabs and window controls.

The window is frameless, so this bar doubles as the drag handle -- it
reports presses to the main window through :attr:`dragStarted`.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QSizePolicy, QWidget

from .. import icons, theme

BAR_HEIGHT = 64


class LogoMark(QWidget):
    """Wordmark plus a three-bar glyph."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(132, 34)
        self._name_font = QFont(theme.FONT_FAMILY)
        self._name_font.setPixelSize(19)
        self._name_font.setWeight(QFont.DemiBold)
        self._name_font.setLetterSpacing(QFont.AbsoluteSpacing, 2.6)
        self._tag_font = QFont(theme.FONT_FAMILY)
        self._tag_font.setPixelSize(19)
        self._tag_font.setWeight(QFont.Light)
        self._tag_font.setLetterSpacing(QFont.AbsoluteSpacing, 2.0)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        cy = self.height() / 2.0

        # Glyph: three rounded bars at descending heights.
        painter.setPen(Qt.NoPen)
        for i, (height, alpha) in enumerate(((21.0, 255), (13.0, 150), (17.0, 210))):
            colour = QColor(theme.ACCENT if i == 0 else theme.TEXT)
            colour.setAlpha(alpha)
            if i == 0:
                painter.setBrush(theme.glow(theme.ACCENT, 70))
                painter.drawRoundedRect(
                    QRectF(-1.0 + i * 7.0, cy - height / 2.0 - 2.0, 7.6, height + 4.0),
                    3.8, 3.8,
                )
            painter.setBrush(colour)
            painter.drawRoundedRect(
                QRectF(1.0 + i * 7.0, cy - height / 2.0, 3.6, height), 1.8, 1.8
            )

        painter.setFont(self._name_font)
        painter.setPen(QPen(theme.TEXT))
        painter.drawText(
            QRectF(28, 0, 66, self.height()), Qt.AlignLeft | Qt.AlignVCenter, "AURA"
        )
        painter.setFont(self._tag_font)
        painter.setPen(QPen(theme.TEXT_MUTED))
        painter.drawText(
            QRectF(94, 0, 40, self.height()), Qt.AlignLeft | Qt.AlignVCenter, "EQ"
        )
        painter.end()


class NavTab(QWidget):
    clicked = Signal(str)

    def __init__(self, key: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self.label = label
        self._active = False
        self._hover = False
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(BAR_HEIGHT)

        self._font = QFont(theme.FONT_FAMILY)
        self._font.setPixelSize(15)
        self._font.setLetterSpacing(QFont.AbsoluteSpacing, 1.3)

        metrics_width = len(label) * 11 + 34
        self.setMinimumWidth(metrics_width)
        self.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(self.minimumWidth(), BAR_HEIGHT)

    def set_active(self, active: bool) -> None:
        if active != self._active:
            self._active = active
            self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.key)
            event.accept()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)

        if self._active:
            colour = theme.TEXT
        elif self._hover:
            colour = theme.TEXT_DIM
        else:
            colour = theme.TEXT_MUTED
        painter.setFont(self._font)
        painter.setPen(QPen(colour))
        painter.drawText(self.rect(), Qt.AlignCenter, self.label)

        if self._active:
            y = self.height() - 15.5
            # Bloom under the indicator so it glows rather than just sits.
            painter.setPen(QPen(theme.glow(theme.ACCENT, 60), 6.0))
            painter.drawLine(QPointF(15.0, y), QPointF(self.width() - 15.0, y))
            painter.setPen(QPen(theme.ACCENT_SOFT, 2.0))
            painter.drawLine(QPointF(13.0, y), QPointF(self.width() - 13.0, y))
        painter.end()


class WindowButton(QPushButton):
    def __init__(self, glyph: str, danger: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self._glyph = glyph
        self._danger = danger
        self.setFixedSize(46, BAR_HEIGHT)
        self.setCursor(Qt.ArrowCursor)
        self.setFlat(True)
        self.setStyleSheet("border: none; background: transparent;")

    def set_glyph(self, glyph: str) -> None:
        self._glyph = glyph
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        if self.underMouse():
            painter.fillRect(
                self.rect(),
                QColor(210, 60, 46) if self._danger else theme.SURFACE_HOVER,
            )
        pm = icons.pixmap("close" if self._glyph == "close" else self._glyph,
                          15, theme.TEXT if self.underMouse() else theme.TEXT_MUTED,
                          1.6, self.devicePixelRatioF())
        painter.drawPixmap(
            QPointF(self.width() / 2 - 7.5, self.height() / 2 - 7.5), pm
        )
        painter.end()


class NavBar(QWidget):
    pageSelected = Signal(str)
    minimizeRequested = Signal()
    maximizeRequested = Signal()
    closeRequested = Signal()
    dragStarted = Signal(object)
    doubleClicked = Signal()

    PAGES = (("home", "HOME"), ("devices", "DEVICES"), ("equalizer", "EQUALIZER"))

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(BAR_HEIGHT)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(22, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(LogoMark(), 0, Qt.AlignVCenter)
        layout.addStretch(1)

        self._tabs: dict[str, NavTab] = {}
        for key, label in self.PAGES:
            tab = NavTab(key, label)
            tab.clicked.connect(self.pageSelected)
            layout.addWidget(tab)
            self._tabs[key] = tab

        layout.addStretch(1)

        self._minimize = WindowButton("minimize")
        self._maximize = WindowButton("maximize")
        self._close = WindowButton("close", danger=True)
        self._minimize.clicked.connect(self.minimizeRequested)
        self._maximize.clicked.connect(self.maximizeRequested)
        self._close.clicked.connect(self.closeRequested)
        for button in (self._minimize, self._maximize, self._close):
            layout.addWidget(button)

        # Keep the tab group visually centred despite the logo and buttons.
        self._logo_width = 132 + 22
        self._buttons_width = 46 * 3

    def set_active(self, key: str) -> None:
        for tab_key, tab in self._tabs.items():
            tab.set_active(tab_key == key)

    def set_maximized(self, maximized: bool) -> None:
        self._maximize.set_glyph("restore" if maximized else "maximize")

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.dragStarted.emit(event)
            event.accept()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.doubleClicked.emit()
            event.accept()
