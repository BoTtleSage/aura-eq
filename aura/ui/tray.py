"""Notification-area icon.

Closing the window hides it here rather than quitting, so processing keeps
running.  The menu carries everything worth reaching without opening the
window: engine power, preset choice, and a real Quit.
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QAction, QActionGroup, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from ..state import AppState


class TrayIcon(QSystemTrayIcon):
    showRequested = Signal()
    quitRequested = Signal()

    def __init__(self, state: AppState, icon: QIcon, parent=None) -> None:
        super().__init__(icon, parent)
        self.state = state
        self._preset_actions: dict[str, QAction] = {}

        self._menu = QMenu()
        self._build_menu()
        self.setContextMenu(self._menu)

        self.activated.connect(self._on_activated)
        self.state.engineChanged.connect(self.refresh)
        self.state.presetChanged.connect(self._rebuild_presets)
        self.refresh()

    # ------------------------------------------------------------------ menu
    def _build_menu(self) -> None:
        self._open_action = QAction("Open Aura EQ", self._menu)
        self._open_action.triggered.connect(self.showRequested)
        self._menu.addAction(self._open_action)
        self._menu.setDefaultAction(self._open_action)

        self._menu.addSeparator()

        # Created before the preset list is built: populating that list calls
        # refresh(), which expects this action to exist.
        self._power_action = QAction("Start processing", self._menu)
        self._power_action.triggered.connect(self._toggle_engine)

        self._preset_menu = self._menu.addMenu("Preset")
        self._preset_group = QActionGroup(self._menu)
        self._preset_group.setExclusive(True)
        self._rebuild_presets()

        self._menu.addAction(self._power_action)

        self._menu.addSeparator()

        quit_action = QAction("Quit", self._menu)
        quit_action.triggered.connect(self.quitRequested)
        self._menu.addAction(quit_action)

    def _rebuild_presets(self) -> None:
        for action in list(self._preset_actions.values()):
            self._preset_group.removeAction(action)
            self._preset_menu.removeAction(action)
        self._preset_actions.clear()

        for preset in self.state.store:
            action = QAction(preset.name, self._preset_menu)
            action.setCheckable(True)
            action.setChecked(preset.name == self.state.active_name)
            action.triggered.connect(
                lambda _checked, name=preset.name: self.state.set_active(name)
            )
            self._preset_group.addAction(action)
            self._preset_menu.addAction(action)
            self._preset_actions[preset.name] = action
        self.refresh()

    # --------------------------------------------------------------- actions
    def _toggle_engine(self) -> None:
        if self.state.engine.running:
            self.state.stop_engine()
        else:
            self.state.start_engine()

    def _on_activated(self, reason) -> None:
        if reason in (
            QSystemTrayIcon.Trigger,
            QSystemTrayIcon.DoubleClick,
        ):
            self.showRequested.emit()

    # --------------------------------------------------------------- refresh
    def refresh(self) -> None:
        running = self.state.engine.running
        self._power_action.setText(
            "Stop processing" if running else "Start processing"
        )
        active = self.state.active_name
        for name, action in self._preset_actions.items():
            action.setChecked(name == active)

        device = self.state.device
        where = f" → {device.name}" if running and device else ""
        self.setToolTip(
            f"Aura EQ — {active}\n"
            f"{'Processing' if running else 'Idle'}{where}"
        )

    def notify_hidden(self) -> None:
        """Told once, the first time the window is closed to the tray."""
        self.showMessage(
            "Aura EQ is still running",
            "Processing continues in the background. "
            "Click the tray icon to reopen, or use Quit to exit.",
            self.icon(),
            4000,
        )
