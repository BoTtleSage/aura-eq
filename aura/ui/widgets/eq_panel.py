"""The ten-band equaliser surface.

Everything -- grid, spectrum, response curve, tracks and handles -- is
painted by this one widget rather than composed from child sliders, so
the response curve can be drawn as a single path across all ten bands.
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from ...config import BAND_LABELS, BANDS, GAIN_MAX, GAIN_MIN, N_BANDS
from ...dsp import biquad
from .. import theme

SCALE_MARKS = (12, 6, 0, -6, -12)

PAD_LEFT = 62
PAD_RIGHT = 18
PAD_TOP = 34
PAD_BOTTOM = 40

HANDLE_R = 9.5
INNER_R = 3.6
HIT_RADIUS = 22.0

SPECTRUM_FLOOR_DB = -74.0
SPECTRUM_CEIL_DB = -6.0


class EQPanel(QWidget):
    bandChanged = Signal(int, float)      # emitted continuously while dragging
    bandReleased = Signal()               # emitted once a drag finishes

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(620, 300)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)

        self._gains = [0.0] * N_BANDS
        self._spectrum = np.full(N_BANDS, -90.0)
        self._show_spectrum = True
        self._show_curve = True
        self._samplerate = 48000.0

        self._drag_band: int | None = None
        self._hover_band: int | None = None
        self._focus_band = 0
        # A locked panel presents the curve without handles or tracks.
        self._locked = False

        # The curve costs a 220-point frequency sweep, so it is rebuilt only
        # when the gains, sample rate or widget size actually change -- not on
        # every spectrum frame.
        self._curve_key: tuple | None = None
        self._curve_path: QPainterPath | None = None
        self._curve_fill: QPainterPath | None = None
        self._curve_pixmap: QPixmap | None = None

        self._label_font = QFont(theme.FONT_FAMILY)
        self._label_font.setPixelSize(11)
        self._value_font = QFont(theme.FONT_FAMILY)
        self._value_font.setPixelSize(11)
        self._value_font.setWeight(QFont.DemiBold)

    # ------------------------------------------------------------------ state
    @property
    def gains(self) -> list[float]:
        return list(self._gains)

    def set_gains(self, gains) -> None:
        self._gains = [
            float(max(GAIN_MIN, min(GAIN_MAX, g))) for g in list(gains)[:N_BANDS]
        ]
        self.update()

    def set_band(self, index: int, value: float) -> None:
        if self._locked:
            return
        value = float(max(GAIN_MIN, min(GAIN_MAX, value)))
        if abs(self._gains[index] - value) < 1e-9:
            return
        self._gains[index] = value
        self.update()
        self.bandChanged.emit(index, value)

    def set_spectrum(self, values) -> None:
        if not self._show_spectrum:
            return
        values = np.asarray(values, dtype=float)
        # A stopped engine keeps handing back the same floor, so skip the
        # repaint unless something moved by a visible amount.
        if values.shape == self._spectrum.shape and np.allclose(
            values, self._spectrum, atol=0.15
        ):
            return
        self._spectrum = values
        self.update()

    def set_show_spectrum(self, on: bool) -> None:
        self._show_spectrum = bool(on)
        if not on:
            self._spectrum = np.full(N_BANDS, -90.0)
        self.update()

    def set_locked(self, locked: bool) -> None:
        """Present the response read-only: no handles, no editing."""
        locked = bool(locked)
        if locked == self._locked:
            return
        self._locked = locked
        if locked:
            self._drag_band = None
            self._hover_band = None
        self.setFocusPolicy(Qt.NoFocus if locked else Qt.StrongFocus)
        self.setCursor(Qt.ArrowCursor)
        self.update()

    @property
    def locked(self) -> bool:
        return self._locked

    def set_show_curve(self, on: bool) -> None:
        self._show_curve = bool(on)
        self.update()

    def invalidate_curve(self) -> None:
        """Drop the cached render, e.g. after the accent colour changes."""
        self._curve_key = None
        self._curve_pixmap = None
        self.update()

    def set_samplerate(self, fs: float) -> None:
        if fs and abs(fs - self._samplerate) > 1.0:
            self._samplerate = float(fs)
            self.update()

    # --------------------------------------------------------------- geometry
    def _plot(self) -> QRectF:
        return QRectF(
            PAD_LEFT,
            PAD_TOP,
            max(1.0, self.width() - PAD_LEFT - PAD_RIGHT),
            max(1.0, self.height() - PAD_TOP - PAD_BOTTOM),
        )

    def _band_x(self, index: int) -> float:
        plot = self._plot()
        if N_BANDS == 1:
            return plot.center().x()
        return plot.left() + plot.width() * index / (N_BANDS - 1)

    def _value_y(self, value: float) -> float:
        plot = self._plot()
        t = (GAIN_MAX - value) / (GAIN_MAX - GAIN_MIN)
        return plot.top() + plot.height() * t

    def _y_value(self, y: float) -> float:
        plot = self._plot()
        t = (y - plot.top()) / max(1.0, plot.height())
        return GAIN_MAX - t * (GAIN_MAX - GAIN_MIN)

    def _band_at(self, pos: QPointF) -> int | None:
        best, best_dist = None, HIT_RADIUS
        for i in range(N_BANDS):
            dist = abs(pos.x() - self._band_x(i))
            if dist < best_dist:
                best, best_dist = i, dist
        return best

    # ------------------------------------------------------------ interaction
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._locked:
            return
        if event.button() != Qt.LeftButton:
            return
        band = self._band_at(event.position())
        if band is None:
            return
        self._drag_band = band
        self._focus_band = band
        self.setFocus(Qt.MouseFocusReason)
        self._apply_pointer(band, event.position().y(), event.modifiers())
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._locked:
            return
        if self._drag_band is not None:
            self._apply_pointer(
                self._drag_band, event.position().y(), event.modifiers()
            )
            event.accept()
            return
        hover = self._band_at(event.position())
        if hover != self._hover_band:
            self._hover_band = hover
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag_band is not None:
            self._drag_band = None
            self.update()
            self.bandReleased.emit()
            event.accept()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if self._locked:
            return
        band = self._band_at(event.position())
        if band is not None:
            self.set_band(band, 0.0)
            self.bandReleased.emit()
            event.accept()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover_band = None
        self.update()

    def wheelEvent(self, event) -> None:  # noqa: N802
        if self._locked:
            return
        band = self._band_at(event.position())
        if band is None:
            return
        steps = event.angleDelta().y() / 120.0
        self.set_band(band, self._gains[band] + steps * 0.5)
        self.bandReleased.emit()
        event.accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self._locked:
            return
        key = event.key()
        step = 0.1 if event.modifiers() & Qt.ShiftModifier else 0.5
        if key == Qt.Key_Left:
            self._focus_band = max(0, self._focus_band - 1)
        elif key == Qt.Key_Right:
            self._focus_band = min(N_BANDS - 1, self._focus_band + 1)
        elif key == Qt.Key_Up:
            self.set_band(self._focus_band, self._gains[self._focus_band] + step)
            self.bandReleased.emit()
        elif key == Qt.Key_Down:
            self.set_band(self._focus_band, self._gains[self._focus_band] - step)
            self.bandReleased.emit()
        elif key in (Qt.Key_0, Qt.Key_Delete, Qt.Key_Backspace):
            self.set_band(self._focus_band, 0.0)
            self.bandReleased.emit()
        else:
            super().keyPressEvent(event)
            return
        self.update()
        event.accept()

    def _apply_pointer(self, band: int, y: float, modifiers) -> None:
        value = self._y_value(y)
        if modifiers & Qt.ShiftModifier:      # fine drag
            value = self._gains[band] + (value - self._gains[band]) * 0.25
        elif not (modifiers & Qt.AltModifier):  # snap near flat unless Alt held
            if abs(value) < 0.45:
                value = 0.0
        self.set_band(band, value)

    # ---------------------------------------------------------------- drawing
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        plot = self._plot()

        self._draw_grid(painter, plot)
        if self._show_spectrum:
            self._draw_spectrum(painter, plot)
        if self._show_curve:
            self._draw_curve(painter, plot)
        if not self._locked:
            self._draw_tracks(painter, plot)
        self._draw_labels(painter, plot)
        painter.end()

    def _draw_grid(self, painter: QPainter, plot: QRectF) -> None:
        painter.setFont(self._label_font)
        for mark in SCALE_MARKS:
            y = self._value_y(mark)
            painter.setPen(QPen(theme.LINE_SOFT if mark else theme.LINE, 1.0))
            if not mark:
                painter.setPen(QPen(theme.glow(theme.ACCENT, 60), 1.0))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))

            painter.setPen(QPen(theme.TEXT_DIM))
            painter.drawText(
                QRectF(0, y - 9, PAD_LEFT - 16, 18),
                Qt.AlignRight | Qt.AlignVCenter,
                f"{mark} dB",
            )

    def _draw_spectrum(self, painter: QPainter, plot: QRectF) -> None:
        if N_BANDS < 2:
            return
        width = (plot.width() / (N_BANDS - 1)) * 0.46
        painter.setPen(Qt.NoPen)
        for i in range(N_BANDS):
            db = float(self._spectrum[i]) if i < len(self._spectrum) else -90.0
            level = (db - SPECTRUM_FLOOR_DB) / (SPECTRUM_CEIL_DB - SPECTRUM_FLOOR_DB)
            level = max(0.0, min(1.0, level))
            if level <= 0.005:
                continue
            height = plot.height() * level
            rect = QRectF(
                self._band_x(i) - width / 2.0,
                plot.bottom() - height,
                width,
                height,
            )
            gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            gradient.setColorAt(0.0, theme.glow(theme.ACCENT_SOFT, 92))
            gradient.setColorAt(1.0, theme.glow(theme.ACCENT, 10))
            painter.setBrush(gradient)
            painter.drawRoundedRect(rect, 3, 3)

    def _rebuild_curve(self, plot: QRectF) -> None:
        freqs = np.logspace(
            np.log10(BANDS[0]), np.log10(BANDS[-1]), 220, dtype=float
        )
        response = biquad.magnitude_response(self._samplerate, self._gains, freqs)

        xs = np.interp(np.log2(freqs), np.log2(np.array(BANDS, dtype=float)),
                       [self._band_x(i) for i in range(N_BANDS)])
        ys = np.clip(
            [self._value_y(v) for v in response],
            plot.top() - 40.0,
            plot.bottom() + 40.0,
        )

        path = QPainterPath(QPointF(float(xs[0]), float(ys[0])))
        for x, y in zip(xs[1:], ys[1:]):
            path.lineTo(float(x), float(y))

        # Soft wash between the curve and the 0 dB line.
        zero_y = self._value_y(0.0)
        fill = QPainterPath(path)
        fill.lineTo(float(xs[-1]), zero_y)
        fill.lineTo(float(xs[0]), zero_y)
        fill.closeSubpath()

        self._curve_path = path
        self._curve_fill = fill

    def _draw_curve(self, painter: QPainter, plot: QRectF) -> None:
        """Blit the cached curve.

        The bloom is four passes over a 220-segment path, which is far too
        expensive to redo on every spectrum frame -- and this widget shares
        the GIL with the audio callback, so a slow paint here is a dropout
        there.  The curve only changes when the gains do, so it is rendered
        once into a pixmap and blitted until something actually moves.
        """
        dpr = self.devicePixelRatioF()
        key = (
            tuple(self._gains),
            self._samplerate,
            self.width(),
            self.height(),
            round(dpr, 2),
            theme.ACCENT.rgba(),
        )
        if key != self._curve_key or self._curve_pixmap is None:
            self._rebuild_curve(plot)
            self._curve_pixmap = self._render_curve(plot, dpr)
            self._curve_key = key
        painter.drawPixmap(0, 0, self._curve_pixmap)

    def _render_curve(self, plot: QRectF, dpr: float) -> QPixmap:
        pixmap = QPixmap(
            max(1, int(self.width() * dpr)), max(1, int(self.height() * dpr))
        )
        pixmap.setDevicePixelRatio(dpr)
        pixmap.fill(Qt.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setClipRect(plot)

        # Vertical wash: strongest at the curve, fading to nothing at the
        # 0 dB line, so the shape reads without flooding the black canvas.
        wash = QLinearGradient(plot.topLeft(), plot.bottomLeft())
        wash.setColorAt(0.0, theme.glow(theme.ACCENT, 74))
        wash.setColorAt(0.5, theme.glow(theme.ACCENT, 30))
        wash.setColorAt(1.0, theme.glow(theme.ACCENT, 6))
        painter.setPen(Qt.NoPen)
        painter.setBrush(wash)
        painter.drawPath(self._curve_fill)

        # Bloom: successively wider, fainter strokes under the sharp one.
        painter.setBrush(Qt.NoBrush)
        for width, alpha in ((7.0, 26), (4.0, 46)):
            painter.setPen(QPen(theme.glow(theme.ACCENT, alpha), width))
            painter.drawPath(self._curve_path)

        painter.setPen(QPen(theme.glow(theme.ACCENT_SOFT, 235), 1.9))
        painter.drawPath(self._curve_path)
        painter.end()
        return pixmap

    def _draw_tracks(self, painter: QPainter, plot: QRectF) -> None:
        for i in range(N_BANDS):
            x = self._band_x(i)
            active = i in (self._drag_band, self._hover_band) or (
                self.hasFocus() and i == self._focus_band
            )

            painter.setPen(
                QPen(theme.LINE if active else theme.LINE_SOFT, 1.4)
            )
            painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))

            y = self._value_y(self._gains[i])
            centre = QPointF(x, y)

            # Every handle carries a faint halo so it floats off the black;
            # the focused one lights up properly.
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.glow(theme.ACCENT, 90 if active else 28))
            painter.drawEllipse(
                centre, HANDLE_R + (7.0 if active else 4.0),
                HANDLE_R + (7.0 if active else 4.0),
            )

            painter.setBrush(theme.BG_BASE)
            painter.setPen(QPen(theme.ACCENT_SOFT if active else theme.TEXT, 2.0))
            painter.drawEllipse(centre, HANDLE_R, HANDLE_R)

            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.ACCENT_SOFT if active else theme.TEXT)
            painter.drawEllipse(centre, INNER_R, INNER_R)

            if active:
                self._draw_value_bubble(painter, plot, x, y, self._gains[i])

    def _draw_value_bubble(
        self, painter: QPainter, plot: QRectF, x: float, y: float, value: float
    ) -> None:
        text = f"{value:+.1f}".replace("+0.0", "0.0")
        painter.setFont(self._value_font)
        width, height = 46.0, 20.0
        top = y - HANDLE_R - 8.0 - height
        if top < plot.top() - PAD_TOP + 2:
            top = y + HANDLE_R + 8.0
        rect = QRectF(x - width / 2.0, top, width, height)

        painter.setPen(QPen(theme.glow(theme.ACCENT, 120), 1.0))
        painter.setBrush(QColor(4, 8, 10, 235))
        painter.drawRoundedRect(rect, 5, 5)
        painter.setPen(QPen(theme.ACCENT_SOFT))
        painter.drawText(rect, Qt.AlignCenter, text)

    def _draw_labels(self, painter: QPainter, plot: QRectF) -> None:
        painter.setFont(self._label_font)
        for i, label in enumerate(BAND_LABELS):
            x = self._band_x(i)
            highlighted = i in (self._drag_band, self._hover_band)
            painter.setPen(QPen(theme.TEXT if highlighted else theme.TEXT_DIM))
            painter.drawText(
                QRectF(x - 34, plot.bottom() + 12, 68, 18),
                Qt.AlignCenter,
                label,
            )
