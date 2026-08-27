"""Devices: choose the capture tap and the render endpoint.

System audio mode taps one endpoint with WASAPI loopback and renders to
another.  They must differ, or the tap re-captures Aura's own output, so
this page makes both sides explicit and offers a working pairing when the
current one collides.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QUrl, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QDesktopServices,
    QFont,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ...dsp.engine import list_capture_devices, list_output_devices, same_endpoint
from ...state import AppState
from .. import icons, theme
from ..widgets.common import Card, caption


class EndpointRow(QWidget):
    """One selectable audio endpoint, used by both lists on this page."""

    clicked = Signal(int)
    ignoreToggled = Signal(str, bool)

    def __init__(
        self,
        index: int,
        name: str,
        meta: str,
        glyph: str = "speaker",
        badge: str = "",
        ignorable: bool = False,
        conflict_text: str = "collides with the other endpoint",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.index = index
        self.name = name
        self._meta = meta
        self._glyph = glyph
        self._badge = badge
        self._conflict_text = conflict_text
        self._selected = False
        self._hover = False
        self._conflict = False
        self._ignored = False
        self.setFixedHeight(62)
        self.setCursor(Qt.PointingHandCursor)

        self._name_font = QFont(theme.FONT_FAMILY)
        self._name_font.setPixelSize(14)
        self._meta_font = QFont(theme.FONT_FAMILY)
        self._meta_font.setPixelSize(11)

        if ignorable:
            self.setContextMenuPolicy(Qt.CustomContextMenu)
            self.customContextMenuRequested.connect(self._menu)

    def set_ignored(self, ignored: bool) -> None:
        if ignored != self._ignored:
            self._ignored = ignored
            self.update()

    def _menu(self, pos) -> None:
        menu = QMenu(self)
        label = (
            "Allow as a suggestion"
            if self._ignored
            else "Never suggest this device"
        )
        action = QAction(label, menu)
        action.triggered.connect(
            lambda: self.ignoreToggled.emit(self.name, not self._ignored)
        )
        menu.addAction(action)
        menu.exec(self.mapToGlobal(pos))

    def set_selected(self, selected: bool) -> None:
        if selected != self._selected:
            self._selected = selected
            self.update()

    def set_conflict(self, conflict: bool) -> None:
        if conflict != self._conflict:
            self._conflict = conflict
            self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.index)
            event.accept()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)

        # Excluded endpoints stay visible and selectable, just visibly muted.
        if self._ignored and not self._selected:
            painter.setOpacity(0.45)

        if self._selected and self._conflict:
            painter.setPen(QPen(QColor(theme.DANGER), 1.4))
            painter.setBrush(theme.glow(theme.DANGER, 26))
        elif self._selected:
            painter.setPen(QPen(QColor(theme.ACCENT), 1.4))
            painter.setBrush(theme.glow(theme.ACCENT, 30))
        elif self._hover:
            painter.setPen(QPen(theme.CARD_BORDER, 1.0))
            painter.setBrush(theme.SURFACE_HOVER)
        else:
            painter.setPen(QPen(theme.CARD_BORDER, 1.0))
            painter.setBrush(theme.SURFACE)
        painter.drawRoundedRect(rect, 8, 8)

        dpr = self.devicePixelRatioF()
        tint = theme.ACCENT if self._selected and not self._conflict else theme.TEXT_DIM
        painter.drawPixmap(
            QPointF(16, rect.center().y() - 9.5),
            icons.pixmap(self._glyph, 19, tint, 1.7, dpr),
        )

        badge = self._badge
        if self._ignored:
            badge = f"{badge}  ·  not suggested" if badge else "not suggested"
        title = self.name + (f"   ·   {badge}" if badge else "")
        painter.setFont(self._name_font)
        painter.setPen(QPen(theme.TEXT))
        painter.drawText(
            QRectF(48, 12, rect.width() - 130, 20),
            Qt.AlignLeft | Qt.AlignVCenter,
            title,
        )

        meta = self._meta
        if self._conflict:
            meta += f"   ·   {self._conflict_text}"
        painter.setFont(self._meta_font)
        painter.setPen(QPen(theme.DANGER if self._conflict else theme.TEXT_MUTED))
        painter.drawText(
            QRectF(48, 31, rect.width() - 130, 18),
            Qt.AlignLeft | Qt.AlignVCenter,
            meta,
        )

        if self._selected:
            painter.drawPixmap(
                QPointF(rect.width() - 36, rect.center().y() - 8),
                icons.pixmap(
                    "check", 16, theme.DANGER if self._conflict else theme.ACCENT,
                    2.2, dpr,
                ),
            )
        painter.end()


class DevicesPage(QWidget):
    def __init__(self, state: AppState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self._capture_rows: list[EndpointRow] = []
        self._output_rows: list[EndpointRow] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(44, 22, 44, 30)
        column.setSpacing(22)

        column.addWidget(self._build_fix_banner())
        column.addWidget(self._build_capture_card())
        column.addWidget(self._build_output_card())
        column.addStretch(1)

        scroll.setWidget(page)

        self.state.engineChanged.connect(self._refresh_selection)
        self.reload()

    # ------------------------------------------------------------------ cards
    def _build_fix_banner(self) -> QWidget:
        self.banner = Card()
        row = QHBoxLayout()
        row.setSpacing(12)

        glyph = QLabel()
        glyph.setPixmap(
            icons.pixmap("warn", 19, theme.DANGER, 1.7, self.devicePixelRatioF())
        )
        glyph.setFixedWidth(22)
        row.addWidget(glyph, 0, Qt.AlignTop)

        self.banner_text = QLabel()
        self.banner_text.setProperty("role", "body")
        self.banner_text.setWordWrap(True)
        row.addWidget(self.banner_text, 1)

        self.fix_button = QPushButton("Apply this")
        self.fix_button.setProperty("variant", "primary")
        self.fix_button.clicked.connect(self._apply_suggestion)
        row.addWidget(self.fix_button, 0, Qt.AlignTop)

        self.banner.body.addLayout(row)
        return self.banner

    def _build_capture_card(self) -> QWidget:
        card = Card("Capture source", "wave")

        sound_settings = QPushButton("Windows sound settings")
        sound_settings.setProperty("variant", "ghost")
        sound_settings.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl("ms-settings:sound"))
        )
        card.add_header_widget(sound_settings)

        rescan = QPushButton("Rescan")
        rescan.setProperty("variant", "ghost")
        rescan.setIcon(icons.icon("reset", 14, theme.TEXT_DIM))
        rescan.clicked.connect(self.reload)
        card.add_header_widget(rescan)

        card.body.addWidget(
            caption(
                "In System audio mode Aura taps this endpoint with WASAPI loopback. "
                "Applications play to whatever Windows has set as the default "
                "playback device, so the tap only hears them if it is that device — "
                "which is why a silent virtual cable makes the best capture source."
            )
        )
        self.capture_holder = QVBoxLayout()
        self.capture_holder.setSpacing(8)
        card.body.addLayout(self.capture_holder)
        return card

    def _build_output_card(self) -> QWidget:
        card = Card("Output device", "speaker")
        card.body.addWidget(
            caption(
                "Processed audio is rendered here — normally your headphones or "
                "speakers. It must be a different endpoint than the capture source."
            )
        )
        self.output_holder = QVBoxLayout()
        self.output_holder.setSpacing(8)
        card.body.addLayout(self.output_holder)
        return card

    # ----------------------------------------------------------------- reload
    def reload(self) -> None:
        _clear(self.capture_holder)
        _clear(self.output_holder)
        self._capture_rows.clear()
        self._output_rows.clear()

        for device in list_capture_devices():
            badges = []
            if device.default:
                badges.append("Windows default")
            if device.virtual:
                badges.append("virtual")
            row = EndpointRow(
                device.index,
                device.name,
                f"{device.channels} ch · {device.samplerate:.0f} Hz",
                glyph="wave",
                badge="  ·  ".join(badges),
                ignorable=True,
                conflict_text="also the output device",
            )
            row.clicked.connect(self._select_capture)
            row.ignoreToggled.connect(self._toggle_ignored)
            self.capture_holder.addWidget(row)
            self._capture_rows.append(row)

        if not self._capture_rows:
            self.capture_holder.addWidget(_empty("No loopback-capable endpoints found."))

        for device in list_output_devices():
            row = EndpointRow(
                device.index,
                device.name,
                f"{device.hostapi} · {device.channels} ch · {device.samplerate:.0f} Hz",
                glyph="speaker",
                badge="Windows default" if device.default else "",
                conflict_text="also the capture source",
            )
            row.clicked.connect(self._select_output)
            self.output_holder.addWidget(row)
            self._output_rows.append(row)

        if not self._output_rows:
            self.output_holder.addWidget(_empty("No output devices found."))

        self._refresh_selection()

    # ------------------------------------------------------------- selection
    def _select_capture(self, index: int) -> None:
        for device in list_capture_devices():
            if device.index == index:
                self.state.set_capture(device)
                break
        self._refresh_selection()

    def _select_output(self, index: int) -> None:
        for device in list_output_devices():
            if device.index == index:
                self.state.set_device(device)
                break
        self._refresh_selection()

    def _toggle_ignored(self, name: str, ignored: bool) -> None:
        self.state.set_capture_ignored(name, ignored)
        self._refresh_selection()

    def _apply_suggestion(self) -> None:
        suggestion = self.state.suggested_capture()
        if suggestion is not None:
            self.state.set_capture(suggestion)
        self._refresh_selection()

    def _refresh_selection(self) -> None:
        capture = self.state.capture
        output = self.state.device
        conflict = self.state.capture_conflict

        for row in self._capture_rows:
            selected = bool(capture) and row.index == capture.index
            row.set_selected(selected)
            row.set_conflict(bool(output) and same_endpoint(row.name, output.name))
            row.set_ignored(self.state.is_capture_ignored(row.name))

        for row in self._output_rows:
            row.set_selected(bool(output) and row.index == output.index)
            row.set_conflict(bool(capture) and same_endpoint(row.name, capture.name))

        suggestion = self.state.suggested_capture() if conflict else None
        self.banner.setVisible(conflict)
        if conflict and suggestion is not None:
            self.banner_text.setText(
                f"Capture and output are both “{output.name}”, so System audio mode "
                f"is blocked. Switch the capture source to “{suggestion.name}”, then "
                f"set that as the Windows playback device — applications will play "
                f"into it and Aura will send the processed audio to {output.name}."
            )
            self.fix_button.setVisible(True)
        elif conflict:
            self.banner_text.setText(
                f"Capture and output are both “{output.name}” and no other endpoint "
                "is available. Install a virtual cable such as VB-Cable, or export "
                "the curve to Equalizer APO from the Home page."
            )
            self.fix_button.setVisible(False)

    def update_meters(self, snapshot: dict, samplerate: float) -> None:
        pass


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.deleteLater()


def _empty(text: str) -> QLabel:
    label = QLabel(text)
    label.setProperty("role", "body")
    return label
