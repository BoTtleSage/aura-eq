"""Preset rail down the left-hand side of the equaliser page."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import (
    QInputDialog,
    QMenu,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import icons, theme

ROW_HEIGHT = 68
RAIL_WIDTH = 268


class PresetRow(QWidget):
    clicked = Signal(str)
    renameRequested = Signal(str)
    resetRequested = Signal(str)

    def __init__(
        self,
        name: str,
        icon_name: str,
        locked: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.name = name
        self.icon_name = icon_name
        self.locked = locked
        self._active = False
        self._hover = False
        self._modified = False

        self.setFixedHeight(ROW_HEIGHT)
        self.setCursor(Qt.PointingHandCursor)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)

        self._font = QFont(theme.FONT_FAMILY)
        self._font.setPixelSize(17)

    def sizeHint(self) -> QSize:
        return QSize(RAIL_WIDTH, ROW_HEIGHT)

    def set_active(self, active: bool) -> None:
        if active != self._active:
            self._active = active
            self.update()

    def set_modified(self, modified: bool) -> None:
        if modified != self._modified:
            self._modified = modified
            self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.name)
            event.accept()

    def _menu(self, pos) -> None:
        if self.locked:
            return
        menu = QMenu(self)
        rename = QAction("Rename…", menu)
        rename.triggered.connect(lambda: self.renameRequested.emit(self.name))
        reset = QAction("Reset to default", menu)
        reset.triggered.connect(lambda: self.resetRequested.emit(self.name))
        menu.addAction(rename)
        menu.addAction(reset)
        menu.exec(self.mapToGlobal(pos))

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect())

        if self._active:
            # Accent wash that fades out to the right, plus a bright bar on the
            # leading edge -- carries the selection without a flat slab of fill.
            wash = QLinearGradient(rect.topLeft(), rect.topRight())
            wash.setColorAt(0.0, theme.glow(theme.ACCENT, 46))
            wash.setColorAt(1.0, theme.glow(theme.ACCENT, 0))
            painter.fillRect(rect, wash)
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.ACCENT)
            painter.drawRoundedRect(QRectF(0.0, 10.0, 3.0, rect.height() - 20.0), 1.5, 1.5)
        elif self._hover:
            painter.fillRect(rect, theme.SURFACE)

        dpr = self.devicePixelRatioF()
        colour = theme.TEXT if self._active else theme.TEXT_DIM
        glyph_colour = theme.ACCENT if self._active else theme.TEXT_MUTED

        if self._active:
            check = icons.pixmap("check", 17, theme.ACCENT, 2.2, dpr)
            painter.drawPixmap(QPointF(26, rect.center().y() - 8.5), check)

        glyph = icons.pixmap(self.icon_name, 23, glyph_colour, 1.7, dpr)
        painter.drawPixmap(QPointF(62, rect.center().y() - 11.5), glyph)

        painter.setFont(self._font)
        painter.setPen(QPen(colour))
        painter.drawText(
            QRectF(101, 0, rect.width() - 112, rect.height()),
            Qt.AlignLeft | Qt.AlignVCenter,
            self.name,
        )

        if self.locked:
            painter.drawPixmap(
                QPointF(rect.width() - 34, rect.center().y() - 7.0),
                icons.pixmap("lock", 14, theme.TEXT_FAINT, 1.7, dpr),
            )
        elif self._modified:
            dot = QColor(theme.ACCENT_SOFT if self._active else theme.ACCENT)
            painter.setPen(Qt.NoPen)
            painter.setBrush(dot)
            painter.drawEllipse(QPointF(rect.width() - 26, rect.center().y()), 3.0, 3.0)

        painter.end()


class PresetSidebar(QWidget):
    presetSelected = Signal(str)
    renameRequested = Signal(str)
    resetRequested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedWidth(RAIL_WIDTH)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 22, 0, 0)
        self._layout.setSpacing(0)
        self._layout.addStretch(1)

        self._rows: dict[str, PresetRow] = {}
        self._active = ""

    def set_presets(self, presets) -> None:
        presets = list(presets)
        # Switching preset re-runs this; only rebuild when the list itself
        # changed, otherwise every click would tear down and recreate rows.
        if [p.name for p in presets] == list(self._rows):
            self.set_active(self._active)
            return

        for row in self._rows.values():
            self._layout.removeWidget(row)
            row.deleteLater()
        self._rows.clear()

        for i, preset in enumerate(presets):
            row = PresetRow(
                preset.name, preset.icon, bool(getattr(preset, "locked", False))
            )
            row.clicked.connect(self.presetSelected)
            row.renameRequested.connect(self.renameRequested)
            row.resetRequested.connect(self.resetRequested)
            self._layout.insertWidget(i, row)
            self._rows[preset.name] = row
        self.set_active(self._active)

    def set_active(self, name: str) -> None:
        self._active = name
        for row_name, row in self._rows.items():
            row.set_active(row_name == name)

    def set_modified(self, name: str, modified: bool) -> None:
        row = self._rows.get(name)
        if row is not None:
            row.set_modified(modified)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        # Hairline separating the rail from the equaliser surface.
        painter.setPen(QPen(theme.LINE_SOFT, 1.0))
        x = self.width() - 0.5
        painter.drawLine(QPointF(x, 12.0), QPointF(x, float(self.height() - 12)))
        painter.end()


def ask_for_name(parent: QWidget, current: str) -> str | None:
    text, ok = QInputDialog.getText(parent, "Rename preset", "Preset name:", text=current)
    text = (text or "").strip()
    return text if ok and text else None
