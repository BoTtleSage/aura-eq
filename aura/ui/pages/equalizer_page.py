"""The equaliser page: preset rail, ten-band surface and processing toggles."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ...config import PREAMP_MAX, PREAMP_MIN
from ...state import AppState
from ..widgets.eq_panel import EQPanel
from ..widgets.sidebar import PresetSidebar, ask_for_name
from ..widgets.toggle import ToggleField


class EqualizerPage(QWidget):
    def __init__(self, state: AppState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self._syncing = False

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.sidebar = PresetSidebar()
        root.addWidget(self.sidebar)

        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(42, 20, 44, 24)
        column.setSpacing(0)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(10)
        self.title = QLabel()
        self.title.setProperty("role", "h1")
        title_row.addWidget(self.title)
        self.locked_badge = QLabel("FIXED PROFILE")
        self.locked_badge.setProperty("role", "muted")
        self.locked_badge.hide()
        title_row.addWidget(self.locked_badge, 0, Qt.AlignVCenter)
        title_row.addStretch(1)
        column.addLayout(title_row)
        column.addSpacing(6)

        self.eq = EQPanel()
        column.addWidget(self.eq, 1)
        column.addSpacing(18)

        column.addLayout(self._build_controls())
        column.addSpacing(22)
        column.addLayout(self._build_footer())

        root.addWidget(content, 1)

        self._connect()
        self.refresh()

    # ----------------------------------------------------------------- layout
    def _build_controls(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(48)

        self.virtualizer = ToggleField(
            "Surround virtualizer",
            "Widens the stereo image for a more spacious, room-like stage.",
        )
        self.virtualizer.setMinimumWidth(240)
        row.addWidget(self.virtualizer, 0, Qt.AlignTop)

        self.leveler = ToggleField(
            "Volume leveler",
            "Evens out loud and quiet passages toward a steady level.",
        )
        self.leveler.setMinimumWidth(240)
        row.addWidget(self.leveler, 0, Qt.AlignTop)

        row.addWidget(self._build_preamp(), 0, Qt.AlignTop)
        row.addStretch(1)
        return row

    def _build_preamp(self) -> QWidget:
        block = QWidget()
        block.setMinimumWidth(230)
        layout = QVBoxLayout(block)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        label = QLabel("Preamp")
        label.setProperty("role", "section")
        header.addWidget(label)
        header.addStretch(1)
        self.preamp_value = QLabel("0.0 dB")
        self.preamp_value.setProperty("role", "value")
        header.addWidget(self.preamp_value)
        layout.addLayout(header)

        self.preamp = QSlider(Qt.Horizontal)
        self.preamp.setRange(int(PREAMP_MIN * 10), int(PREAMP_MAX * 10))
        self.preamp.setSingleStep(1)
        self.preamp.setPageStep(10)
        self.preamp.setFixedHeight(22)
        layout.addWidget(self.preamp)

        hint = QLabel("Trims level before the EQ so boosts do not clip.")
        hint.setProperty("role", "muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch(1)
        return block

    def _build_footer(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)

        self.default_button = QPushButton("Default")
        self.default_button.setMinimumWidth(124)
        row.addWidget(self.default_button)

        self.flatten_button = QPushButton("Flatten")
        self.flatten_button.setProperty("variant", "ghost")
        row.addWidget(self.flatten_button)

        row.addStretch(1)

        self.hint = QLabel(
            "Drag a handle to shape a band  ·  double-click to zero it  ·  "
            "right-click a preset to rename"
        )
        self.hint.setProperty("role", "muted")
        row.addWidget(self.hint)
        return row

    # --------------------------------------------------------------- wiring
    def _connect(self) -> None:
        self.sidebar.presetSelected.connect(self.state.set_active)
        self.sidebar.renameRequested.connect(self._rename)
        self.sidebar.resetRequested.connect(self.state.reset_preset)

        self.eq.bandChanged.connect(self._on_band)
        self.virtualizer.toggled.connect(self._on_virtualizer)
        self.leveler.toggled.connect(self._on_leveler)
        self.preamp.valueChanged.connect(self._on_preamp)

        self.default_button.clicked.connect(
            lambda: self.state.reset_preset(self.state.active_name)
        )
        self.flatten_button.clicked.connect(self._flatten)

        self.state.presetChanged.connect(self.refresh)
        self.state.curveChanged.connect(self._refresh_modified)

    def _on_band(self, index: int, value: float) -> None:
        if self._syncing:
            return
        self.state.set_band(index, value)

    def _on_virtualizer(self, checked: bool) -> None:
        if not self._syncing:
            self.state.set_virtualizer(checked)

    def _on_leveler(self, checked: bool) -> None:
        if not self._syncing:
            self.state.set_leveler(checked)

    def _on_preamp(self, raw: int) -> None:
        value = raw / 10.0
        self.preamp_value.setText(f"{value:+.1f} dB".replace("+0.0", "0.0"))
        if not self._syncing:
            self.state.set_preamp(value)

    def _flatten(self) -> None:
        self.state.set_gains([0.0] * len(self.state.preset.gains))
        self.refresh()

    def _rename(self, name: str) -> None:
        new = ask_for_name(self, name)
        if not new or new == name:
            return
        if not self.state.rename(name, new):
            QMessageBox.warning(
                self, "Rename preset", f"A preset named “{new}” already exists."
            )

    # -------------------------------------------------------------- refresh
    def refresh(self) -> None:
        preset = self.state.preset
        self._syncing = True
        try:
            self.sidebar.set_presets(list(self.state.store))
            self.sidebar.set_active(self.state.active_name)
            self.title.setText(preset.name)
            self.eq.set_gains(preset.gains)
            self.virtualizer.setChecked(preset.virtualizer)
            self.leveler.setChecked(preset.leveler)
            self.preamp.setValue(int(round(preset.preamp * 10)))

            locked = bool(getattr(preset, "locked", False))
            self.eq.set_locked(locked)
            self.locked_badge.setVisible(locked)
            self.preamp.setEnabled(not locked)
            self.default_button.setEnabled(not locked)
            self.flatten_button.setEnabled(not locked)
            self.hint.setText(
                "A fixed profile — the curve is tuned and not adjustable. "
                "Pick a Custom slot to shape your own."
                if locked else
                "Drag a handle to shape a band  ·  double-click to zero it  ·  "
                "right-click a preset to rename"
            )
            self.preamp_value.setText(
                f"{preset.preamp:+.1f} dB".replace("+0.0", "0.0")
            )
        finally:
            self._syncing = False
        self._refresh_modified()

    def _refresh_modified(self) -> None:
        for name in self.state.store.names:
            self.sidebar.set_modified(name, self.state.is_modified(name))

    def update_meters(self, snapshot: dict, samplerate: float) -> None:
        self.eq.set_samplerate(samplerate)
        self.eq.set_spectrum(snapshot["spectrum"])
