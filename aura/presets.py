"""Preset model and persistence.

A preset carries the ten band gains plus the two processing toggles, so
switching profiles restores a complete listening setup rather than just a
curve.  Factory presets can be edited freely; "Default" restores them.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field, asdict
from typing import Iterator

from .config import GAIN_MAX, GAIN_MIN, N_BANDS, PRESET_FILE, _read_json, _write_json

# Bumped when the shipped presets change in a way that needs saved data
# rewritten rather than merely merged.
PRESET_SCHEMA = 2


@dataclass
class Preset:
    name: str
    icon: str
    gains: list[float] = field(default_factory=lambda: [0.0] * N_BANDS)
    virtualizer: bool = False
    leveler: bool = False
    preamp: float = 0.0
    builtin: bool = True
    # A fixed profile: the curve is presented, not edited.
    locked: bool = False
    # Accent palette this preset runs under (see theme.ACCENT_SCHEMES).
    accent: str = "cyan"

    def clamped(self) -> list[float]:
        return [max(GAIN_MIN, min(GAIN_MAX, g)) for g in self.gains]


# Factory curves.  "Custom 1" ships with the reference curve so a fresh
# install opens on something musical rather than a flat line.
FACTORY: list[Preset] = [
    Preset(
        name="DS Mode",
        icon="ds",
        gains=[12.0, 4.5, 6.5, 3.0, -0.5, 3.0, 0.0, 0.0, 3.5, 6.5],
        virtualizer=True,
        leveler=False,
        preamp=-4.0,
        locked=True,
        accent="neon",
    ),
    Preset(
        name="Game",
        icon="game",
        gains=[4.0, 2.0, -1.0, -2.5, 0.0, 2.0, 4.0, 5.0, 4.0, 2.0],
        virtualizer=True,
        leveler=True,
        preamp=-2.0,
    ),
    Preset(
        name="Movie",
        icon="movie",
        gains=[5.0, 4.0, 1.0, -1.0, 0.0, 2.0, 3.0, 3.0, 4.0, 5.0],
        virtualizer=True,
        leveler=False,
        preamp=-3.0,
    ),
    Preset(
        name="Music",
        icon="music",
        gains=[4.0, 3.0, 1.0, 0.0, -1.0, 0.0, 1.0, 2.0, 3.0, 3.0],
        virtualizer=False,
        leveler=False,
        preamp=-2.0,
    ),
    Preset(
        name="Voice",
        icon="voice",
        gains=[-6.0, -4.0, -1.0, 1.0, 3.0, 4.0, 4.0, 3.0, 1.0, -1.0],
        virtualizer=False,
        leveler=True,
        preamp=0.0,
    ),
    Preset(name="Custom 1", icon="custom", builtin=False),
    Preset(name="Custom 2", icon="custom", builtin=False),
    Preset(name="Custom 3", icon="custom", builtin=False),
]


class PresetStore:
    """Holds the live preset list and mirrors it to disk."""

    def __init__(self) -> None:
        self._presets: list[Preset] = copy.deepcopy(FACTORY)
        self.load()

    # -- container behaviour ------------------------------------------------
    def __iter__(self) -> Iterator[Preset]:
        return iter(self._presets)

    def __len__(self) -> int:
        return len(self._presets)

    @property
    def names(self) -> list[str]:
        return [p.name for p in self._presets]

    def get(self, name: str) -> Preset:
        for p in self._presets:
            if p.name == name:
                return p
        return self._presets[0]

    def index_of(self, name: str) -> int:
        for i, p in enumerate(self._presets):
            if p.name == name:
                return i
        return 0

    def at(self, index: int) -> Preset:
        return self._presets[index]

    # -- editing ------------------------------------------------------------
    def factory_for(self, name: str) -> Preset | None:
        for p in FACTORY:
            if p.name == name:
                return copy.deepcopy(p)
        return None

    def reset_to_factory(self, name: str) -> Preset:
        """Restore one preset to its shipped state (flat if user-created)."""
        idx = self.index_of(name)
        factory = self.factory_for(name)
        if factory is None:
            current = self._presets[idx]
            factory = Preset(
                name=current.name,
                icon=current.icon,
                gains=[0.0] * N_BANDS,
                builtin=current.builtin,
            )
        self._presets[idx] = factory
        self.save()
        return factory

    # -- persistence --------------------------------------------------------
    def load(self) -> None:
        data = _read_json(PRESET_FILE)
        if isinstance(data, list):
            entries, version = data, 1          # pre-schema bare list
        elif isinstance(data, dict):
            entries = data.get("presets") or []
            version = int(data.get("version", 1))
        else:
            return
        by_name = {}
        for entry in entries:
            if not isinstance(entry, dict) or "name" not in entry:
                continue
            gains = entry.get("gains") or []
            if len(gains) != N_BANDS:
                continue
            by_name[entry["name"]] = entry
        merged: list[Preset] = []
        for base in copy.deepcopy(FACTORY):
            saved = by_name.pop(base.name, None)
            if saved:
                base.gains = [float(g) for g in saved["gains"]]
                base.virtualizer = bool(saved.get("virtualizer", base.virtualizer))
                base.leveler = bool(saved.get("leveler", base.leveler))
                base.preamp = float(saved.get("preamp", base.preamp))
            merged.append(base)
        self._presets = merged

        if version < PRESET_SCHEMA:
            self._migrate(version)
            self.save()

    def _migrate(self, from_version: int) -> None:
        if from_version < 2:
            # DS Mode now carries the curve Custom 1 used to ship with, so
            # the saved Custom 1 is flattened rather than left duplicating it.
            custom = self.get("Custom 1")
            custom.gains = [0.0] * N_BANDS
            custom.preamp = 0.0

    def save(self) -> None:
        _write_json(
            PRESET_FILE,
            {
                "version": PRESET_SCHEMA,
                "presets": [asdict(p) for p in self._presets],
            },
        )
