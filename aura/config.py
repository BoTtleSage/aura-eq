"""Application-wide constants and on-disk settings."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

APP_NAME = "Aura EQ"
APP_ID = "AuraEQ"

# Ten-band graphic equaliser, ISO octave centres.
BANDS: tuple[int, ...] = (32, 64, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
N_BANDS = len(BANDS)

GAIN_MIN = -12.0
GAIN_MAX = 12.0
PREAMP_MIN = -12.0
PREAMP_MAX = 12.0

BAND_LABELS: tuple[str, ...] = tuple(
    f"{b // 1000} kHz" if b >= 1000 else f"{b} Hz" for b in BANDS
)

CONFIG_DIR = Path(os.environ.get("APPDATA", Path.home())) / APP_ID
PRESET_FILE = CONFIG_DIR / "presets.json"
SETTINGS_FILE = CONFIG_DIR / "settings.json"

DEFAULT_SETTINGS: dict[str, Any] = {
    "active_preset": "Custom 1",
    "source": "system",          # system | file | noise
    # Endpoints are stored by name: device indices shift as hardware and
    # virtual drivers come and go between runs.
    "output_device_name": "",
    "capture_device_name": "",
    # Endpoints the user never wants recommended as a capture tap.
    "ignored_captures": [],
    "buffer_mode": "balanced",   # low | balanced | safe
    "master_volume": 1.0,
    "auto_start": True,          # begin processing as soon as the app opens
    "close_to_tray": True,       # closing the window hides it instead of quitting
    "tray_notified": False,      # whether the "still running" hint has been shown
    "last_file": "",
    "page": "settings",
}


def ensure_config_dir() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)


def _read_json(path: Path) -> Any | None:
    try:
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _write_json(path: Path, payload: Any) -> None:
    ensure_config_dir()
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    os.replace(tmp, path)


def load_settings() -> dict[str, Any]:
    data = _read_json(SETTINGS_FILE)
    settings = dict(DEFAULT_SETTINGS)
    if isinstance(data, dict):
        settings.update({k: v for k, v in data.items() if k in DEFAULT_SETTINGS})
    return settings


def save_settings(settings: dict[str, Any]) -> None:
    _write_json(SETTINGS_FILE, settings)
