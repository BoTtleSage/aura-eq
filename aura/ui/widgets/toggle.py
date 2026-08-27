"""Pill toggle switch with an animated knob."""
from __future__ import annotations

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QLabel, QVBoxLayout, QWidget

from .. import theme

TRACK_W = 56
TRACK_H = 26
KNOB_R = 10.0


class ToggleSwitch(QAbstractButton):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFixedSize(TRACK_W, TRACK_H)

        self._offset = 0.0
        self._anim = QPropertyAnimation(self, b"offset", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._animate)

    def sizeHint(self) -> QSize:
        return QSize(TRACK_W, TRACK_H)

    # -- animated property ---------------------------------------------------
    def _get_offset(self) -> float:
        return self._offset

    def _set_offset(self, value: float) -> None:
        self._offset = value
        self.update()

    offset = Property(float, _get_offset, _set_offset)

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._offset)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def setChecked(self, checked: bool) -> None:  # noqa: N802 - Qt casing
        super().setChecked(checked)
        # Jump straight to position when set programmatically while hidden.
        if not self.isVisible():
            self._anim.stop()
            self._set_offset(1.0 if checked else 0.0)

    # -- painting ------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        t = self._offset
        radius = TRACK_H / 2.0
        track = QRectF(0.5, 0.5, TRACK_W - 1.0, TRACK_H - 1.0)

        off_track = QColor(255, 255, 255, 22)
        on_track = theme.glow(theme.ACCENT, 80)
        painter.setPen(QPen(_blend(theme.CARD_BORDER, theme.ACCENT, t), 1.0))
        painter.setBrush(_blend(off_track, on_track, t))
        painter.drawRoundedRect(track, radius, radius)

        if t > 0.02:
            # Halo around the lit knob, matching the EQ handles.
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.glow(theme.ACCENT, int(60 * t)))
            painter.drawEllipse(
                QRectF(radius + (TRACK_W - TRACK_H) * t - KNOB_R - 4.0,
                       radius - KNOB_R - 4.0,
                       (KNOB_R + 4.0) * 2, (KNOB_R + 4.0) * 2)
            )

        travel = TRACK_W - TRACK_H
        cx = radius + travel * t
        knob = QColor(theme.TEXT_MUTED)
        knob_on = QColor(theme.ACCENT_SOFT)
        painter.setPen(Qt.NoPen)
        painter.setBrush(_blend(knob, knob_on, t))
        painter.drawEllipse(QRectF(cx - KNOB_R, radius - KNOB_R, KNOB_R * 2, KNOB_R * 2))

        if self.hasFocus():
            painter.setPen(QPen(theme.glow(theme.ACCENT_SOFT, 170), 1.4))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(track.adjusted(-2, -2, 2, 2), radius + 2, radius + 2)

        painter.end()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.toggle()
            event.accept()
            return
        super().keyPressEvent(event)


def _blend(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
        int(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


class ToggleField(QWidget):
    """A titled toggle with an On/Off caption, as used on the EQ page."""

    toggled = Signal(bool)

    def __init__(
        self,
        title: str,
        description: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self._title = QLabel(title)
        self._title.setProperty("role", "section")
        layout.addWidget(self._title)

        row = QWidget()
        row_layout = QVBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(0)

        holder = QWidget()
        from PySide6.QtWidgets import QHBoxLayout

        hbox = QHBoxLayout(holder)
        hbox.setContentsMargins(0, 0, 0, 0)
        hbox.setSpacing(12)

        self.switch = ToggleSwitch()
        self._state = QLabel("Off")
        self._state.setProperty("role", "body")
        self._state.setMinimumWidth(28)

        hbox.addWidget(self.switch)
        hbox.addWidget(self._state)
        hbox.addStretch(1)
        row_layout.addWidget(holder)
        layout.addWidget(row)

        if description:
            hint = QLabel(description)
            hint.setProperty("role", "muted")
            hint.setWordWrap(True)
            layout.addWidget(hint)

        layout.addStretch(1)
        self.switch.toggled.connect(self._on_toggled)

    def _on_toggled(self, checked: bool) -> None:
        self._state.setText("On" if checked else "Off")
        self.toggled.emit(checked)

    def isChecked(self) -> bool:  # noqa: N802
        return self.switch.isChecked()

    def setChecked(self, checked: bool) -> None:  # noqa: N802
        self.switch.setChecked(checked)
        self._state.setText("On" if checked else "Off")
