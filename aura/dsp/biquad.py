"""RBJ biquad design for the ten-band graphic equaliser.

Every band is a peaking filter, the classic hardware graphic-EQ
arrangement.  Shelves at the two extremes would sound marginally
smoother, but a shelf only reaches half its gain at its own centre
frequency, so the drawn response would sag away from the outer handles.
Matching what the handles promise matters more here.
"""
from __future__ import annotations

import numpy as np
from scipy.signal import sosfreqz

from ..config import BANDS

# One octave between neighbouring centres -> Q of ~1.41 for flat summing.
PEAK_Q = 1.41


def _peaking(fs: float, f0: float, gain_db: float, q: float) -> np.ndarray:
    a = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * np.pi * f0 / fs
    cos_w0 = np.cos(w0)
    alpha = np.sin(w0) / (2.0 * q)

    b0 = 1.0 + alpha * a
    b1 = -2.0 * cos_w0
    b2 = 1.0 - alpha * a
    a0 = 1.0 + alpha / a
    a1 = -2.0 * cos_w0
    a2 = 1.0 - alpha / a
    return np.array([b0, b1, b2, a0, a1, a2]) / a0


def band_kind(index: int) -> str:
    """Equalizer APO's name for the shape used on this band."""
    return "PK"


def band_q(index: int) -> float:
    return PEAK_Q


def design(fs: float, gains: list[float] | np.ndarray) -> np.ndarray:
    """Return a second-order-section matrix for the given band gains."""
    nyquist = fs / 2.0
    sections = []
    for f0, gain in zip(BANDS, gains):
        # Keep centres clear of Nyquist so coefficients stay stable at 44.1 k.
        centre = min(float(f0), nyquist * 0.94)
        sections.append(_peaking(fs, centre, float(gain), PEAK_Q))
    return np.asarray(sections, dtype=np.float64)


def magnitude_response(
    fs: float, gains: list[float] | np.ndarray, freqs: np.ndarray, preamp_db: float = 0.0
) -> np.ndarray:
    """Combined magnitude of the cascade, in dB, at the given frequencies."""
    sos = design(fs, gains)
    worN = 2.0 * np.pi * np.clip(freqs, 1.0, fs / 2.0 - 1.0) / fs
    _, h = sosfreqz(sos, worN=worN)
    with np.errstate(divide="ignore"):
        db = 20.0 * np.log10(np.maximum(np.abs(h), 1e-9))
    return db + preamp_db
