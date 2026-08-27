"""Shared application state.

Owns the preset store, the DSP chain and the audio engine, and is the
single place the pages read from and write to.  Disk writes are debounced
so dragging a slider does not hammer the preset file.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal

from .config import (
    GAIN_MAX,
    GAIN_MIN,
    PREAMP_MAX,
    PREAMP_MIN,
    load_settings,
    save_settings,
)
from .dsp.chain import Chain
from .dsp.engine import (
    AudioEngine,
    CaptureInfo,
    DeviceInfo,
    EngineError,
    default_capture_device,
    default_output_device,
    list_capture_devices,
    list_output_devices,
    same_endpoint,
    suggest_capture,
)
from .presets import Preset, PresetStore

SAVE_DELAY_MS = 700


class AppState(QObject):
    presetChanged = Signal(str)     # a different preset became active
    curveChanged = Signal()         # the active preset's values changed
    engineChanged = Signal()        # engine started, stopped or re-targeted
    errorRaised = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.store = PresetStore()
        self.settings = load_settings()
        self.chain = Chain()
        self.engine = AudioEngine(self.chain)

        names = self.store.names
        self._active = self.settings.get("active_preset") or names[0]
        if self._active not in names:
            self._active = names[0]

        self._device: DeviceInfo | None = self._restore_device()
        self._capture: CaptureInfo | None = self._restore_capture()
        self.engine.ignored_captures = tuple(
            self.settings.get("ignored_captures") or ()
        )
        self.engine.buffer_mode = str(self.settings.get("buffer_mode") or "balanced")

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(SAVE_DELAY_MS)
        self._save_timer.timeout.connect(self._flush)

        self.apply_to_chain()

    # --------------------------------------------------------------- devices
    def _restore_device(self) -> DeviceInfo | None:
        saved = (self.settings.get("output_device_name") or "").strip()
        if saved:
            for device in list_output_devices():
                if same_endpoint(device.name, saved):
                    return device
        return default_output_device()

    def _restore_capture(self) -> CaptureInfo | None:
        saved = (self.settings.get("capture_device_name") or "").strip()
        if saved:
            for device in list_capture_devices():
                if same_endpoint(device.name, saved):
                    return device
        return default_capture_device()

    @property
    def device(self) -> DeviceInfo | None:
        return self._device

    def set_device(self, device: DeviceInfo | None) -> None:
        self._device = device
        self.settings["output_device_name"] = device.name if device else ""
        self._schedule_save()
        if self.engine.running:
            self.restart_engine()
        else:
            self.engineChanged.emit()

    @property
    def capture(self) -> CaptureInfo | None:
        return self._capture

    def set_capture(self, capture: CaptureInfo | None) -> None:
        self._capture = capture
        self.settings["capture_device_name"] = capture.name if capture else ""
        self._schedule_save()
        if self.engine.running and self.engine.mode == "system":
            self.restart_engine()
        else:
            self.engineChanged.emit()

    @property
    def capture_conflict(self) -> bool:
        """True when the capture tap and the output are the same endpoint."""
        return bool(
            self._capture
            and self._device
            and same_endpoint(self._capture.name, self._device.name)
        )

    # -- capture/render buffering ------------------------------------------
    @property
    def buffer_mode(self) -> str:
        return str(self.settings.get("buffer_mode") or "balanced")

    def set_buffer_mode(self, mode: str) -> None:
        if mode == self.buffer_mode:
            return
        self.settings["buffer_mode"] = mode
        self.engine.buffer_mode = mode
        self._schedule_save()
        # The cushion is sized when the capture stream opens.
        if self.engine.running and self.engine.mode == "system":
            self.restart_engine()
        else:
            self.engineChanged.emit()

    def suggested_capture(self) -> CaptureInfo | None:
        return suggest_capture(self._device, None, self.ignored_captures)

    # -- capture endpoints excluded from recommendations -------------------
    @property
    def ignored_captures(self) -> tuple[str, ...]:
        return tuple(self.settings.get("ignored_captures") or ())

    def is_capture_ignored(self, name: str) -> bool:
        return any(same_endpoint(name, other) for other in self.ignored_captures)

    def set_capture_ignored(self, name: str, ignored: bool) -> None:
        """Exclude (or restore) an endpoint as a suggested capture tap.

        Selecting it by hand still works; this only governs what Aura
        recommends.
        """
        current = [
            other for other in self.ignored_captures
            if not same_endpoint(name, other)
        ]
        if ignored:
            current.append(name)
        self.settings["ignored_captures"] = current
        self.engine.ignored_captures = tuple(current)
        self._schedule_save()
        self.engineChanged.emit()

    # ----------------------------------------------------------------- preset
    @property
    def active_name(self) -> str:
        return self._active

    @property
    def preset(self) -> Preset:
        return self.store.get(self._active)

    def set_active(self, name: str) -> None:
        if name == self._active:
            return
        self._active = name
        self.settings["active_preset"] = name
        self.apply_to_chain()
        self._schedule_save()
        self.presetChanged.emit(name)

    def is_modified(self, name: str) -> bool:
        """True when a preset no longer matches the values it shipped with."""
        factory = self.store.factory_for(name)
        if factory is None:
            return False
        current = self.store.get(name)
        return (
            any(abs(a - b) > 1e-6 for a, b in zip(current.gains, factory.gains))
            or current.virtualizer != factory.virtualizer
            or current.leveler != factory.leveler
            or abs(current.preamp - factory.preamp) > 1e-6
        )

    # ---------------------------------------------------------------- editing
    @property
    def locked(self) -> bool:
        """True when the active preset is a fixed profile."""
        return bool(getattr(self.preset, "locked", False))

    def set_band(self, index: int, value: float) -> None:
        if self.locked:
            return
        preset = self.preset
        preset.gains[index] = float(max(GAIN_MIN, min(GAIN_MAX, value)))
        self.chain.set_band(index, preset.gains[index])
        self._schedule_save()
        self.curveChanged.emit()

    def set_gains(self, gains) -> None:
        if self.locked:
            return
        preset = self.preset
        preset.gains = [float(max(GAIN_MIN, min(GAIN_MAX, g))) for g in gains]
        self.chain.set_gains(preset.gains)
        self._schedule_save()
        self.curveChanged.emit()

    def set_preamp(self, value: float) -> None:
        if self.locked:
            return
        preset = self.preset
        preset.preamp = float(max(PREAMP_MIN, min(PREAMP_MAX, value)))
        self.chain.set_preamp(preset.preamp)
        self._schedule_save()
        self.curveChanged.emit()

    def set_virtualizer(self, on: bool) -> None:
        self.preset.virtualizer = bool(on)
        self.chain.set_virtualizer(bool(on))
        self._schedule_save()
        self.curveChanged.emit()

    def set_leveler(self, on: bool) -> None:
        self.preset.leveler = bool(on)
        self.chain.set_leveler(bool(on))
        self._schedule_save()
        self.curveChanged.emit()

    def set_master(self, value: float) -> None:
        self.settings["master_volume"] = float(value)
        self.chain.set_master(float(value))
        self._schedule_save()

    def rename(self, old: str, new: str) -> bool:
        if getattr(self.store.get(old), "locked", False):
            return False
        if new in self.store.names and new != old:
            return False
        preset = self.store.get(old)
        preset.name = new
        if self._active == old:
            self._active = new
            self.settings["active_preset"] = new
        self.store.save()
        self.presetChanged.emit(self._active)
        return True

    def reset_preset(self, name: str) -> None:
        if getattr(self.store.get(name), "locked", False):
            return
        self.store.reset_to_factory(name)
        if name == self._active:
            self.apply_to_chain()
        self.presetChanged.emit(self._active)

    def apply_to_chain(self) -> None:
        preset = self.preset
        self.chain.set_gains(preset.gains)
        self.chain.set_preamp(preset.preamp)
        self.chain.set_virtualizer(preset.virtualizer)
        self.chain.set_leveler(preset.leveler)
        self.chain.set_master(float(self.settings.get("master_volume", 1.0)))

    # ----------------------------------------------------------------- engine
    def start_engine(self, mode: str | None = None, file_path: str | None = None) -> bool:
        mode = mode or self.settings.get("source", "system")
        file_path = file_path or self.settings.get("last_file") or None
        try:
            self.engine.start(mode, self._device, file_path, self._capture)
        except EngineError as exc:
            self.errorRaised.emit(str(exc))
            self.engineChanged.emit()
            return False
        except Exception as exc:  # pragma: no cover - driver-specific failures
            self.errorRaised.emit(f"Could not start audio: {exc}")
            self.engineChanged.emit()
            return False

        self.settings["source"] = mode
        if file_path:
            self.settings["last_file"] = file_path
        self._schedule_save()
        self.engineChanged.emit()
        return True

    def stop_engine(self) -> None:
        self.engine.stop()
        self.engineChanged.emit()

    def restart_engine(self) -> None:
        if self.engine.running:
            mode = self.engine.mode
            self.engine.stop()
            self.start_engine(mode)
        else:
            self.engineChanged.emit()

    # ------------------------------------------------------------ persistence
    def _schedule_save(self) -> None:
        self._save_timer.start()

    def _flush(self) -> None:
        self.store.save()
        save_settings(self.settings)

    def shutdown(self) -> None:
        self._save_timer.stop()
        self._flush()
        self.engine.stop()
