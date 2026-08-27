"""Export a preset as an Equalizer APO configuration.

Aura's own engine has to be told which endpoint to play to.  Equalizer APO
installs as an audio processing object inside the Windows audio stack, so
a curve exported there applies to every application with no routing at
all.  This module only *writes text* -- installing or including the file
is left to the user.
"""
from __future__ import annotations

from pathlib import Path

from ..config import BANDS
from .biquad import band_kind

from .biquad import PEAK_Q

APO_DIRS = (
    Path(r"C:\Program Files\EqualizerAPO\config"),
    Path(r"C:\Program Files (x86)\EqualizerAPO\config"),
)


def find_config_dir() -> Path | None:
    for path in APO_DIRS:
        if path.is_dir():
            return path
    return None


def is_installed() -> bool:
    return find_config_dir() is not None


def generate(preset) -> str:
    """Render a preset as an Equalizer APO config file."""
    lines = [
        f"# {preset.name} - exported from Aura EQ",
        "#",
        "# Load with Equalizer APO's Configuration Editor, or add",
        "#     Include: AuraEQ.txt",
        "# to config.txt.",
        "",
        f"Preamp: {preset.preamp:.1f} dB",
    ]
    for i, (freq, gain) in enumerate(zip(BANDS, preset.gains)):
        lines.append(
            f"Filter {i + 1}: ON {band_kind(i)} Fc {freq} Hz "
            f"Gain {gain:.1f} dB Q {PEAK_Q}"
        )

    notes = []
    if preset.virtualizer:
        notes.append("surround virtualizer")
    if preset.leveler:
        notes.append("volume leveler")
    if notes:
        joined = " and ".join(notes)
        stage = (
            f"the {joined} is an Aura EQ processing stage"
            if len(notes) == 1
            else f"the {joined} are Aura EQ processing stages"
        )
        lines += [
            "",
            f"# Note: {stage}",
            "# with no Equalizer APO equivalent -- only the curve is exported.",
        ]
    return "\n".join(lines) + "\n"


def default_export_path() -> Path:
    directory = find_config_dir() or Path.home() / "Downloads"
    return directory / "AuraEQ.txt"
