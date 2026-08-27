"""Small shared building blocks: cards, level meters, section headings."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import icons, theme


class Card(QWidget):
    """Translucent rounded panel used to group controls."""

    def __init__(
        self,
        title: str = "",
        icon_name: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._outer = QVBoxLayout(self)
        self._outer.setContentsMargins(22, 18, 22, 20)
        self._outer.setSpacing(14)

        if title:
            header = QWidget()
            row = QHBoxLayout(header)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(10)
            if icon_name:
                glyph = QLabel()
                glyph.setPixmap(
                    icons.pixmap(icon_name, 17, theme.TEXT_DIM, 1.7,
                                 self.devicePixelRatioF())
                )
                glyph.setFixedWidth(19)
                row.addWidget(glyph, 0, Qt.AlignVCenter)
            label = QLabel(title)
            label.setProperty("role", "section")
            row.addWidget(label)
            row.addStretch(1)
            self._header_row = row
            self._outer.addWidget(header)
        else:
            self._header_row = None

        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(12)
        self._outer.addLayout(self.body)

    def add_header_widget(self, widget: QWidget) -> None:
        if self._header_row is not None:
            self._header_row.addWidget(widget)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = 12.0

        painter.setPen(QPen(theme.CARD_BORDER, 1.0))
        painter.setBrush(theme.CARD)
        painter.drawRoundedRect(rect, radius, radius)

        # Glass highlight along the top edge -- reads as a lit bevel and gives
        # the panel an edge to catch without lifting the fill off black.
        edge = QLinearGradient(rect.topLeft(), rect.topRight())
        edge.setColorAt(0.0, QColor(255, 255, 255, 0))
        edge.setColorAt(0.5, theme.CARD_EDGE)
        edge.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(QPen(edge, 1.0))
        painter.drawLine(
            QPointF(rect.left() + radius, rect.top()),
            QPointF(rect.right() - radius, rect.top()),
        )
        painter.end()


class LevelMeter(QWidget):
    """Horizontal peak meter with a slow-falling hold marker."""

    def __init__(self, label: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(20)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._label = label
        self._level = 0.0
        self._peak = 0.0
        self._font = QFont(theme.FONT_FAMILY)
        self._font.setPixelSize(10)

    def set_level(self, value: float) -> None:
        value = max(0.0, min(1.0, float(value)))
        # Instant attack keeps transients visible; the release is eased.
        self._level = value if value > self._level else self._level * 0.80
        self._peak = value if value > self._peak else max(self._level, self._peak - 0.012)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        left = 0.0
        if self._label:
            painter.setFont(self._font)
            painter.setPen(QPen(theme.TEXT_MUTED))
            painter.drawText(
                QRectF(0, 0, 26, self.height()),
                Qt.AlignLeft | Qt.AlignVCenter,
                self._label,
            )
            left = 32.0

        track = QRectF(left, self.height() / 2 - 3.5, self.width() - left, 7.0)
        painter.setPen(Qt.NoPen)
        painter.setBrush(theme.SURFACE_SUNKEN)
        painter.drawRoundedRect(track, 3.5, 3.5)

        if self._level > 0.001:
            fill = QRectF(track)
            fill.setWidth(track.width() * self._level)
            gradient = QLinearGradient(fill.topLeft(), fill.topRight())
            gradient.setColorAt(0.0, theme.ACCENT)
            gradient.setColorAt(0.72, theme.ACCENT.lighter(115))
            gradient.setColorAt(1.0, theme.DANGER if self._level > 0.92 else theme.ACCENT.lighter(125))
            painter.setBrush(gradient)
            painter.drawRoundedRect(fill, 3.5, 3.5)

        if self._peak > 0.01:
            x = track.left() + track.width() * self._peak
            painter.setPen(QPen(theme.glow(theme.ACCENT_SOFT, 210), 1.6))
            painter.drawLine(
                QPointF(x, track.top() - 1.5), QPointF(x, track.bottom() + 1.5)
            )
        painter.end()


class StatusDot(QWidget):
    """Small state indicator that pulses while the engine is live."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(10, 10)
        self._active = False

    def set_active(self, active: bool) -> None:
        if active != self._active:
            self._active = active
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        colour = QColor(theme.GOOD) if self._active else QColor(255, 255, 255, 80)
        if self._active:
            halo = QColor(colour)
            halo.setAlpha(70)
            painter.setPen(Qt.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(QRectF(0, 0, 10, 10))
        painter.setPen(Qt.NoPen)
        painter.setBrush(colour)
        painter.drawEllipse(QRectF(2.5, 2.5, 5, 5))
        painter.end()


def heading(text: str, role: str = "h2") -> QLabel:
    label = QLabel(text)
    label.setProperty("role", role)
    return label


def caption(text: str) -> QLabel:
    label = QLabel(text)
    label.setProperty("role", "muted")
    label.setWordWrap(True)
    return label


class SegmentedControl(QWidget):
    """Row of mutually exclusive options in a single pill."""

    changed = Signal(str)

    def __init__(self, options, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._options = list(options)          # [(key, label), ...]
        self._current = self._options[0][0] if self._options else ""
        self._hover = -1
        self.setFixedHeight(36)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._font = QFont(theme.FONT_FAMILY)
        self._font.setPixelSize(13)

    @property
    def current(self) -> str:
        return self._current

    def set_current(self, key: str) -> None:
        if key != self._current and any(k == key for k, _ in self._options):
            self._current = key
            self.update()

    def _index_at(self, x: float) -> int:
        if not self._options:
            return -1
        width = self.width() / len(self._options)
        index = int(x // width)
        return max(0, min(len(self._options) - 1, index))

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            return
        index = self._index_at(event.position().x())
        if index >= 0:
            key = self._options[index][0]
            if key != self._current:
                self._current = key
                self.update()
                self.changed.emit(key)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        index = self._index_at(event.position().x())
        if index != self._hover:
            self._hover = index
            self.update()

    def leaveEvent(self, event) -> None:
        self._hover = -1
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(theme.CARD_BORDER, 1.0))
        painter.setBrush(theme.SURFACE_SUNKEN)
        painter.drawRoundedRect(rect, 6, 6)

        if not self._options:
            painter.end()
            return

        width = rect.width() / len(self._options)
        painter.setFont(self._font)
        for i, (key, label) in enumerate(self._options):
            cell = QRectF(rect.left() + i * width, rect.top(), width, rect.height())
            if key == self._current:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(theme.ACCENT))
                painter.drawRoundedRect(cell.adjusted(2.5, 2.5, -2.5, -2.5), 4, 4)
                painter.setPen(QPen(theme.ON_ACCENT))
            elif i == self._hover:
                painter.setPen(Qt.NoPen)
                painter.setBrush(theme.SURFACE_HOVER)
                painter.drawRoundedRect(cell.adjusted(2.5, 2.5, -2.5, -2.5), 4, 4)
                painter.setPen(QPen(theme.TEXT))
            else:
                painter.setPen(QPen(theme.TEXT_DIM))
            painter.drawText(cell, Qt.AlignCenter, label)
        painter.end()
