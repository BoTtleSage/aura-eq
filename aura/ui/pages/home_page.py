"""Home: engine status, source selection, output metering and APO export."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ... import autostart
from ...dsp import apo
from ...dsp.engine import BLOCK_FRAMES, BUFFER_MS, TYPICAL_LATENCY_MS
from ...state import AppState
from .. import icons, theme
from ..widgets.common import Card, LevelMeter, SegmentedControl, StatusDot, caption
from ..widgets.toggle import ToggleSwitch

SOURCES = (
    ("system", "System audio"),
    ("file", "Audio file"),
    ("noise", "Pink noise"),
)

AUDIO_FILTER = "Audio (*.wav *.flac *.ogg *.mp3 *.aiff *.aif);;All files (*)"

BUFFER_CHOICES = (
    ("game", "Game"),
    ("low", "Low"),
    ("balanced", "Balanced"),
    ("safe", "Safe"),
)


class HomePage(QWidget):
    def __init__(self, state: AppState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        page = QWidget()
        grid = QGridLayout(page)
        grid.setContentsMargins(44, 22, 44, 30)
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(22)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        grid.addWidget(self._build_hero(), 0, 0, 1, 2)
        grid.addWidget(self._build_source(), 1, 0)
        grid.addWidget(self._build_output(), 1, 1)
        grid.addWidget(self._build_startup(), 2, 0, 1, 2)
        grid.addWidget(self._build_apo(), 3, 0, 1, 2)
        grid.setRowStretch(4, 1)

        scroll.setWidget(page)

        self.state.engineChanged.connect(self.refresh)
        self.state.presetChanged.connect(self.refresh)
        self.state.curveChanged.connect(self._refresh_preset_line)
        self.refresh()

    # ------------------------------------------------------------------ cards
    def _build_hero(self) -> QWidget:
        card = Card()
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)

        self.dot = StatusDot()
        row.addWidget(self.dot, 0, Qt.AlignVCenter)

        text_column = QVBoxLayout()
        text_column.setSpacing(4)
        self.status_title = QLabel("Processing idle")
        self.status_title.setProperty("role", "h2")
        self.status_detail = QLabel()
        self.status_detail.setProperty("role", "body")
        text_column.addWidget(self.status_title)
        text_column.addWidget(self.status_detail)
        row.addLayout(text_column)
        row.addStretch(1)

        self.power_button = QPushButton("Start processing")
        self.power_button.setProperty("variant", "primary")
        self.power_button.setMinimumWidth(178)
        self.power_button.setMinimumHeight(40)
        self.power_button.setIcon(icons.icon("power", 16, theme.ON_ACCENT, 2.0))
        self.power_button.clicked.connect(self._toggle_engine)
        row.addWidget(self.power_button, 0, Qt.AlignVCenter)

        card.body.addLayout(row)

        self.warning = QLabel()
        self.warning.setProperty("role", "danger")
        self.warning.setWordWrap(True)
        self.warning.hide()
        card.body.addWidget(self.warning)
        return card

    def _build_source(self) -> QWidget:
        card = Card("Source", "wave")

        self.source_control = SegmentedControl(SOURCES)
        self.source_control.changed.connect(self._on_source)
        card.body.addWidget(self.source_control)

        self.source_hint = caption("")
        card.body.addWidget(self.source_hint)

        file_row = QHBoxLayout()
        file_row.setSpacing(10)
        self.file_label = QLabel("No file selected")
        self.file_label.setProperty("role", "body")
        self.file_label.setWordWrap(False)
        self.file_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        browse = QPushButton("Choose file…")
        browse.clicked.connect(self._choose_file)
        file_row.addWidget(self.file_label, 1)
        file_row.addWidget(browse, 0)
        self.file_widget = QWidget()
        self.file_widget.setLayout(file_row)
        card.body.addWidget(self.file_widget)

        card.body.addStretch(1)
        return card

    def _build_output(self) -> QWidget:
        card = Card("Output", "speaker")

        self.device_label = QLabel("—")
        self.device_label.setProperty("role", "body")
        self.device_label.setWordWrap(True)
        card.body.addWidget(self.device_label)

        volume_row = QHBoxLayout()
        volume_row.setSpacing(12)
        label = QLabel("Volume")
        label.setProperty("role", "muted")
        label.setFixedWidth(54)
        self.volume = QSlider(Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(int(self.state.settings.get("master_volume", 1.0) * 100))
        self.volume.valueChanged.connect(lambda v: self.state.set_master(v / 100.0))
        self.volume_value = QLabel(f"{self.volume.value()}%")
        self.volume_value.setProperty("role", "value")
        self.volume_value.setFixedWidth(44)
        self.volume_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.volume.valueChanged.connect(lambda v: self.volume_value.setText(f"{v}%"))
        volume_row.addWidget(label)
        volume_row.addWidget(self.volume, 1)
        volume_row.addWidget(self.volume_value)
        card.body.addLayout(volume_row)

        buffer_row = QHBoxLayout()
        buffer_row.setSpacing(12)
        buffer_label = QLabel("Buffer")
        buffer_label.setProperty("role", "muted")
        buffer_label.setFixedWidth(54)
        self.buffer_control = SegmentedControl(BUFFER_CHOICES)
        self.buffer_control.changed.connect(self.state.set_buffer_mode)
        buffer_row.addWidget(buffer_label)
        buffer_row.addWidget(self.buffer_control, 1)
        card.body.addLayout(buffer_row)

        self.buffer_hint = caption("")
        card.body.addWidget(self.buffer_hint)

        self.meter_in = LevelMeter("IN")
        self.meter_out = LevelMeter("OUT")
        card.body.addWidget(self.meter_in)
        card.body.addWidget(self.meter_out)

        self.engine_detail = QLabel("—")
        self.engine_detail.setProperty("role", "muted")
        card.body.addWidget(self.engine_detail)

        self.dropouts = QLabel("")
        self.dropouts.setProperty("role", "muted")
        self.dropouts.setToolTip(
            "buffer  = jitter buffer ran dry\n"
            "capture = Windows dropped audio before Aura saw it\n"
            "output  = the sound card starved\n"
            "peak    = slowest audio callback; dropouts are likely if this "
            "approaches the block time"
        )
        card.body.addWidget(self.dropouts)
        card.body.addStretch(1)
        return card

    def _build_startup(self) -> QWidget:
        card = Card("Startup and tray", "power")

        self.auto_start_switch = self._setting_row(
            card,
            "Start processing on launch",
            "Begin equalising as soon as Aura opens, without pressing Start.",
            bool(self.state.settings.get("auto_start", True)),
            self._on_auto_start,
        )
        self.close_tray_switch = self._setting_row(
            card,
            "Close to the notification area",
            "Closing the window keeps processing running in the tray. "
            "Use Quit on the tray icon to exit properly.",
            bool(self.state.settings.get("close_to_tray", True)),
            self._on_close_to_tray,
        )
        self.login_switch = self._setting_row(
            card,
            "Start with Windows",
            "Launches hidden in the tray at sign-in, with processing already "
            "running. Writes a per-user entry; no admin rights needed.",
            autostart.is_enabled(),
            self._on_launch_at_login,
        )
        self.login_status = caption("")
        card.body.addWidget(self.login_status)
        self._refresh_login_status()
        return card

    def _setting_row(self, card, title, description, checked, handler):
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)

        column = QVBoxLayout()
        column.setSpacing(2)
        label = QLabel(title)
        label.setProperty("role", "body")
        hint = QLabel(description)
        hint.setProperty("role", "muted")
        hint.setWordWrap(True)
        column.addWidget(label)
        column.addWidget(hint)
        row.addLayout(column, 1)

        switch = ToggleSwitch()
        switch.setChecked(checked)
        switch.toggled.connect(handler)
        row.addWidget(switch, 0, Qt.AlignVCenter)

        card.body.addWidget(holder)
        return switch

    def _on_auto_start(self, checked: bool) -> None:
        self.state.settings["auto_start"] = bool(checked)
        self.state._schedule_save()

    def _on_close_to_tray(self, checked: bool) -> None:
        self.state.settings["close_to_tray"] = bool(checked)
        self.state._schedule_save()

    def _on_launch_at_login(self, checked: bool) -> None:
        if not autostart.set_enabled(bool(checked)):
            QMessageBox.warning(
                self,
                "Start with Windows",
                "Could not update the startup entry. Windows refused the "
                "registry write.",
            )
            self.login_switch.setChecked(autostart.is_enabled())
        self._refresh_login_status()

    def _refresh_login_status(self) -> None:
        if autostart.is_enabled():
            self.login_status.setText(f"Registered as:  {autostart.registered_command()}")
        elif autostart.is_frozen():
            self.login_status.setText("")
        else:
            self.login_status.setText(
                "Running from source — the entry would launch Python directly. "
                "Build the .exe for a cleaner startup entry."
            )

    def _build_apo(self) -> QWidget:
        card = Card("System-wide with Equalizer APO", "export")

        self.preset_line = QLabel()
        self.preset_line.setProperty("role", "body")
        card.body.addWidget(self.preset_line)

        card.body.addWidget(
            caption(
                "Aura processes audio itself, which means it needs its own output "
                "endpoint. Equalizer APO instead installs inside the Windows audio "
                "stack, so an exported curve applies to every app with no routing. "
                "Only the ten bands and preamp transfer — the virtualizer and "
                "leveler are Aura's own stages."
            )
        )

        row = QHBoxLayout()
        row.setSpacing(12)
        self.apo_status = QLabel()
        self.apo_status.setProperty("role", "muted")
        row.addWidget(self.apo_status, 1)

        export = QPushButton("Export curve…")
        export.setIcon(icons.icon("export", 15, theme.TEXT))
        export.clicked.connect(self._export_apo)
        row.addWidget(export)
        card.body.addLayout(row)
        return card

    def refresh_accent(self) -> None:
        """The power icon is tinted at build time, so rebuild it."""
        self.power_button.setIcon(icons.icon("power", 16, theme.ON_ACCENT, 2.0))

    # ------------------------------------------------------------------ slots
    def _toggle_engine(self) -> None:
        if self.state.engine.running:
            self.state.stop_engine()
        else:
            self.state.start_engine(self.source_control.current)

    def _on_source(self, key: str) -> None:
        self.state.settings["source"] = key
        self.refresh()
        if self.state.engine.running:
            self.state.stop_engine()
            self.state.start_engine(key)

    def _choose_file(self) -> None:
        start = self.state.settings.get("last_file") or os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose an audio file", start, AUDIO_FILTER
        )
        if not path:
            return
        self.state.settings["last_file"] = path
        self.source_control.set_current("file")
        self.state.settings["source"] = "file"
        self.refresh()
        if self.state.engine.running:
            self.state.stop_engine()
        self.state.start_engine("file", path)

    def _export_apo(self) -> None:
        preset = self.state.preset
        default = str(apo.default_export_path())
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Equalizer APO config", default, "Config (*.txt);;All files (*)"
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(apo.generate(preset))
        except OSError as exc:
            QMessageBox.warning(self, "Export failed", str(exc))
            return
        QMessageBox.information(
            self,
            "Curve exported",
            f"Wrote {preset.name} to:\n{path}\n\n"
            "In Equalizer APO, add this line to config.txt:\n"
            f"    Include: {os.path.basename(path)}",
        )

    # ---------------------------------------------------------------- refresh
    def refresh(self) -> None:
        engine = self.state.engine
        running = engine.running

        self.source_control.set_current(self.state.settings.get("source", "system"))
        mode = self.source_control.current

        self.dot.set_active(running)
        self.power_button.setText("Stop processing" if running else "Start processing")
        self.status_title.setText("Processing active" if running else "Processing idle")

        device = self.state.device
        device_name = device.name if device else "No output device"
        self.device_label.setText(device_name)

        if running:
            source_name = engine.source.name if engine.source else mode
            origin = (
                engine.source.name
                if engine.mode == "system" and engine.source
                else dict(SOURCES).get(engine.mode, engine.mode)
            )
            self.status_detail.setText(f"{origin} → {device_name}")
            detail = (
                f"{engine.samplerate:.0f} Hz · {engine.chain.channels} ch · "
                f"512-frame blocks ({512 / max(engine.samplerate, 1) * 1000:.1f} ms)"
            )
            if engine.exclusive:
                detail += " · exclusive"
            source = engine.source
            ring = getattr(source, "ring", None)
            if ring is not None and ring.underruns:
                detail += f" · {ring.underruns} dropout(s) — try a larger buffer"
            self.engine_detail.setText(detail)
            _ = source_name
        else:
            self.status_detail.setText(
                f"Preset “{self.state.active_name}” is ready. "
                "Start processing to hear it."
            )
            self.engine_detail.setText("Engine stopped")
            self.meter_in.set_level(0.0)
            self.meter_out.set_level(0.0)

        buffer_mode = self.state.buffer_mode
        self.buffer_control.set_current(buffer_mode)
        cushion = BUFFER_MS.get(buffer_mode, 64)
        typical = TYPICAL_LATENCY_MS.get(buffer_mode, 85)
        frames = BLOCK_FRAMES.get(buffer_mode, 512)
        if buffer_mode == "game":
            self.buffer_hint.setText(
                f"Lowest delay this design allows: about {typical} ms "
                f"end-to-end ({frames}-frame blocks, {cushion} ms cushion), and "
                "exclusive output where the device grants it. Not zero — "
                "capture, cushion and render buffers each cost time. Drop to "
                "Low if you hear clicks under load."
            )
        else:
            self.buffer_hint.setText(
                f"About {typical} ms end-to-end ({frames}-frame blocks, "
                f"{cushion} ms cushion). Raise it if you hear clicks; lower it "
                "for tighter sync with video."
            )

        self.file_widget.setVisible(mode == "file")
        last_file = self.state.settings.get("last_file") or ""
        self.file_label.setText(
            os.path.basename(last_file) if last_file else "No file selected"
        )
        self.file_label.setToolTip(last_file)

        self.source_hint.setText(
            {
                "system": "Captures everything Windows is playing through a WASAPI "
                          "loopback tap.",
                "file": "Plays a local file through the chain — the quickest way to "
                        "audition a curve.",
                "noise": "Pink noise reads flat per octave, so the curve you set is "
                         "the curve you hear.",
            }.get(mode, "")
        )

        self._refresh_warning(mode)
        self._refresh_preset_line()

        installed = apo.is_installed()
        self.apo_status.setText(
            f"Equalizer APO detected at {apo.find_config_dir()}"
            if installed
            else "Equalizer APO not detected — the file can still be exported anywhere."
        )

    def _refresh_warning(self, mode: str) -> None:
        if mode != "system" or not self.state.capture_conflict:
            self.warning.hide()
            return

        device = self.state.device
        suggestion = self.state.suggested_capture()
        if suggestion is not None:
            self.warning.setText(
                f"Capture and output are both “{device.name}”, so System audio mode "
                f"is blocked — the loopback tap would re-record Aura's own output. "
                f"Fix it on the Devices page: capture “{suggestion.name}”, then make "
                f"that the Windows playback device."
            )
        else:
            self.warning.setText(
                f"Capture and output are both “{device.name}” and no other endpoint "
                "is available. Install a virtual cable such as VB-Cable, or export "
                "the curve to Equalizer APO below."
            )
        self.warning.show()

    def _refresh_preset_line(self) -> None:
        preset = self.state.preset
        stages = []
        if preset.virtualizer:
            stages.append("virtualizer")
        if preset.leveler:
            stages.append("leveler")
        extra = f" · {', '.join(stages)} on" if stages else ""
        self.preset_line.setText(
            f"Active preset: {preset.name} · preamp {preset.preamp:+.1f} dB{extra}"
        )

    def update_meters(self, snapshot: dict, samplerate: float) -> None:
        if not self.state.engine.running:
            return
        self.meter_in.set_level(snapshot["in_peak"])
        self.meter_out.set_level(snapshot["out_peak"])
        self._refresh_dropouts()

    def _refresh_dropouts(self) -> None:
        """Live dropout counters — these name which stage is glitching."""
        engine = self.state.engine
        ring = getattr(engine.source, "ring", None)
        overflows = getattr(engine.source, "overflows", 0)
        parts = [
            f"buffer {ring.underruns if ring else 0}",
            f"capture {overflows}",
            f"output {engine.output_underflows}",
            f"peak {engine.callback_max_ms:.1f} ms",
        ]
        clean = (
            (not ring or not ring.underruns)
            and not overflows
            and not engine.output_underflows
        )
        self.dropouts.setText(
            ("No dropouts · " if clean else "Dropouts · ") + "  ·  ".join(parts)
        )
