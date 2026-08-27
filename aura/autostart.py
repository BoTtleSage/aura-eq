"""Register the app to launch with Windows.

Uses the per-user Run key, so no elevation is needed and nothing outside
this account is touched.  The registered command carries ``--tray`` so a
login launch comes up silent, in the notification area, with processing
already running.
"""
from __future__ import annotations

import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "AuraEQ"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def launch_command() -> str:
    """The command Windows should run at login, quoted for the registry."""
    if is_frozen():
        return f'"{Path(sys.executable).resolve()}" --tray'

    # Running from source: prefer pythonw.exe so no console window appears.
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    interpreter = pythonw if pythonw.exists() else exe
    return f'"{interpreter}" -m aura --tray'


def _open_key(write: bool):
    import winreg

    access = winreg.KEY_SET_VALUE if write else winreg.KEY_READ
    return winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, access)


def is_enabled() -> bool:
    try:
        import winreg

        with _open_key(write=False) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return bool(value)
    except (ImportError, OSError):
        return False


def registered_command() -> str | None:
    try:
        import winreg

        with _open_key(write=False) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return str(value)
    except (ImportError, OSError):
        return None


def enable() -> bool:
    try:
        import winreg

        with _open_key(write=True) as key:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, launch_command())
        return True
    except (ImportError, OSError):
        return False


def disable() -> bool:
    try:
        import winreg

        with _open_key(write=True) as key:
            winreg.DeleteValue(key, VALUE_NAME)
        return True
    except FileNotFoundError:
        return True          # already absent
    except (ImportError, OSError):
        return False


def set_enabled(enabled: bool) -> bool:
    return enable() if enabled else disable()
