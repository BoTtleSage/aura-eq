"""The real-time signal chain.

    preamp -> 10-band EQ -> surround virtualizer -> volume leveler
           -> master trim -> soft limiter

Parameters are written from the UI thread and read from the audio thread,
so every setter parks its value behind a lock and the audio thread folds
pending changes in at the top of each block.  Band gains glide toward
their target instead of snapping, which keeps slider drags click-free.
"""
from __future__ import annotations

import threading

import numpy as np
from scipy.signal import lfilter, sosfilt

from ..config import BANDS, N_BANDS
from . import biquad

# Band edges for the spectrum analyser: octave-wide around each centre.
_EDGES = np.array([b / np.sqrt(2.0) for b in BANDS] + [BANDS[-1] * np.sqrt(2.0)])

FFT_SIZE = 2048
_WINDOW = np.hanning(FFT_SIZE).astype(np.float32)

# Volume leveler targets.
LEVELER_TARGET_DB = -19.0
LEVELER_MAX_BOOST_DB = 12.0
LEVELER_MAX_CUT_DB = -9.0
LEVELER_FLOOR_DB = -55.0

LIMIT_THRESHOLD = 0.891  # -1 dBFS


def _db_to_lin(db: float) -> float:
    return float(10.0 ** (db / 20.0))


class Chain:
    def __init__(self, fs: float = 48000.0, channels: int = 2) -> None:
        self._lock = threading.Lock()

        # Pending (UI-thread) values.
        self._target_gains = np.zeros(N_BANDS, dtype=np.float64)
        self._target_preamp = 0.0
        self._virtualizer = False
        self._leveler = False
        self._master = 1.0
        self._bypass = False

        # Audio-thread state.
        self.fs = float(fs)
        self.channels = int(channels)
        self._gains = np.zeros(N_BANDS, dtype=np.float64)
        self._preamp_lin = 1.0
        self._preamp_target_lin = 1.0
        self._sos = biquad.design(self.fs, self._gains)
        self._zi = np.zeros((self._sos.shape[0], 2, self.channels))

        self._delay: np.ndarray | None = None
        self._delay_pos = 0
        self._side_lp_state = np.zeros(1)
        self._side_lp_ba: tuple | None = None
        self._lev_env = LEVELER_FLOOR_DB
        self._lev_gain = 1.0

        # Raised-cosine ramp applied to the first blocks after a stream
        # opens: hardware unmute clicks and the irregular callbacks while
        # WASAPI settles both land inside it.
        self._fade_total = 0
        self._fade_done = 0

        self._analysis = np.zeros(FFT_SIZE, dtype=np.float32)
        self._spectrum = np.full(N_BANDS, -90.0)
        self._freqs = np.fft.rfftfreq(FFT_SIZE, 1.0 / self.fs)
        self._band_sel: list[np.ndarray] = []

        # Metering, read by the UI thread.
        self.in_peak = 0.0
        self.out_peak = 0.0
        self.leveler_db = 0.0

        self._configure(self.fs, self.channels)

    # ------------------------------------------------------------------ setup
    def _configure(self, fs: float, channels: int) -> None:
        self.fs = float(fs)
        self.channels = max(1, int(channels))
        self._sos = biquad.design(self.fs, self._gains)
        self._zi = np.zeros((self._sos.shape[0], 2, self.channels))
        delay_len = max(64, int(self.fs * 0.030))
        self._delay = np.zeros(delay_len, dtype=np.float64)
        self._delay_pos = 0
        # One-pole low-pass splitting the side channel, as (b, a).
        alpha = float(np.exp(-2.0 * np.pi * 180.0 / self.fs))
        self._side_lp_ba = (np.array([1.0 - alpha]), np.array([1.0, -alpha]))
        self._side_lp_state = np.zeros(1)
        self._lev_env = LEVELER_FLOOR_DB
        self._lev_gain = 1.0
        self._analysis[:] = 0.0

        # Precompute analyser bin masks once per sample rate.
        self._freqs = np.fft.rfftfreq(FFT_SIZE, 1.0 / self.fs)
        self._band_sel = []
        for i in range(N_BANDS):
            sel = np.where((self._freqs >= _EDGES[i]) & (self._freqs < _EDGES[i + 1]))[0]
            if sel.size == 0:
                sel = np.array([int(np.argmin(np.abs(self._freqs - BANDS[i])))])
            self._band_sel.append(sel)

    def prepare(self, fs: float, channels: int) -> None:
        """Called from the audio thread when a stream opens."""
        with self._lock:
            self._configure(fs, channels)

    def reset(self) -> None:
        with self._lock:
            self._zi[:] = 0.0
            if self._delay is not None:
                self._delay[:] = 0.0
            self._lev_env = LEVELER_FLOOR_DB
            self._lev_gain = 1.0
            self._spectrum[:] = -90.0
            self._analysis[:] = 0.0
            self.in_peak = self.out_peak = 0.0
            self.leveler_db = 0.0

    # --------------------------------------------------------------- setters
    def set_gains(self, gains) -> None:
        with self._lock:
            self._target_gains = np.asarray(gains, dtype=np.float64).copy()

    def set_band(self, index: int, value: float) -> None:
        with self._lock:
            self._target_gains[index] = float(value)

    def set_preamp(self, db: float) -> None:
        with self._lock:
            self._target_preamp = float(db)

    def set_virtualizer(self, on: bool) -> None:
        with self._lock:
            self._virtualizer = bool(on)

    def set_leveler(self, on: bool) -> None:
        with self._lock:
            self._leveler = bool(on)

    def set_master(self, value: float) -> None:
        with self._lock:
            self._master = float(max(0.0, min(1.0, value)))

    def begin_fade_in(self, seconds: float = 0.18) -> None:
        """Ramp the output up from silence over the next ``seconds``."""
        with self._lock:
            self._fade_total = max(1, int(self.fs * seconds))
            self._fade_done = 0

    def _apply_fade(self, y: np.ndarray) -> np.ndarray:
        if self._fade_done >= self._fade_total:
            return y
        n = y.shape[0]
        idx = np.arange(self._fade_done, self._fade_done + n, dtype=np.float64)
        env = np.clip(idx / self._fade_total, 0.0, 1.0)
        env = 0.5 - 0.5 * np.cos(np.pi * env)
        self._fade_done += n
        return y * env[:, None]

    def set_bypass(self, on: bool) -> None:
        with self._lock:
            self._bypass = bool(on)

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "in_peak": self.in_peak,
                "out_peak": self.out_peak,
                "leveler_db": self.leveler_db,
                "spectrum": self._spectrum.copy(),
            }

    # -------------------------------------------------------------- internals
    def _refresh_coeffs(self) -> None:
        """Glide current gains toward target; redesign only when they move."""
        delta = self._target_gains - self._gains
        moving = np.abs(delta) > 1e-4
        if moving.any():
            self._gains += delta * 0.35
            settled = np.abs(self._target_gains - self._gains) < 1e-3
            self._gains[settled] = self._target_gains[settled]
            self._sos = biquad.design(self.fs, self._gains)

    def _virtualize(self, x: np.ndarray) -> np.ndarray:
        """Widen the stereo image with a delayed side tap; bass stays centred."""
        if x.shape[1] < 2 or self._delay is None:
            return x
        left, right = x[:, 0], x[:, 1]
        mid = (left + right) * 0.5
        side = (left - right) * 0.5

        # One-pole split so low frequencies are not smeared across the image.
        b, a = self._side_lp_ba
        lp, self._side_lp_state = lfilter(b, a, side, zi=self._side_lp_state)
        side_hp = side - lp

        # A delayed copy of the widened side signal creates the sense of space.
        n = side.shape[0]
        buf = self._delay
        blen = buf.shape[0]
        tap = int(self.fs * 0.014)
        write_idx = (self._delay_pos + np.arange(n)) % blen
        delayed = buf[(write_idx - tap) % blen].copy()
        buf[write_idx] = side_hp
        self._delay_pos = int((self._delay_pos + n) % blen)

        wide = side_hp * 1.55 + delayed * 0.45 + lp
        out = np.empty_like(x)
        out[:, 0] = mid + wide
        out[:, 1] = mid - wide
        if x.shape[1] > 2:
            out[:, 2:] = x[:, 2:]
        return out

    def _level(self, x: np.ndarray) -> np.ndarray:
        """Slow automatic gain ride toward a constant perceived loudness."""
        rms = float(np.sqrt(np.mean(np.square(x))) + 1e-12)
        rms_db = 20.0 * np.log10(rms)

        # Faster to pull down than to push up, so transients are not chased.
        coeff = 0.25 if rms_db > self._lev_env else 0.06
        self._lev_env += (rms_db - self._lev_env) * coeff

        if self._lev_env < LEVELER_FLOOR_DB:
            desired_db = 0.0
        else:
            desired_db = LEVELER_TARGET_DB - self._lev_env
        desired_db = max(LEVELER_MAX_CUT_DB, min(LEVELER_MAX_BOOST_DB, desired_db))

        target = _db_to_lin(desired_db)
        smooth = 0.2 if target < self._lev_gain else 0.05
        new_gain = self._lev_gain + (target - self._lev_gain) * smooth

        ramp = np.linspace(self._lev_gain, new_gain, x.shape[0], dtype=np.float64)
        self._lev_gain = new_gain
        self.leveler_db = 20.0 * np.log10(max(new_gain, 1e-6))
        return x * ramp[:, None]

    @staticmethod
    def _soft_limit(x: np.ndarray) -> np.ndarray:
        """Transparent below -1 dBFS, soft-knee above; never hard-clips."""
        mag = np.abs(x)
        over = mag > LIMIT_THRESHOLD
        if not over.any():
            return x
        head = 1.0 - LIMIT_THRESHOLD
        excess = (mag[over] - LIMIT_THRESHOLD) / head
        x = x.copy()
        x[over] = np.sign(x[over]) * (LIMIT_THRESHOLD + head * np.tanh(excess))
        return x

    def _analyse(self, x: np.ndarray) -> None:
        mono = x.mean(axis=1).astype(np.float32)
        n = mono.shape[0]
        if n >= FFT_SIZE:
            self._analysis[:] = mono[-FFT_SIZE:]
        else:
            self._analysis[:-n] = self._analysis[n:]
            self._analysis[-n:] = mono

        spec = np.abs(np.fft.rfft(self._analysis * _WINDOW))
        norm = 2.0 / float(np.sum(_WINDOW))
        for i, sel in enumerate(self._band_sel):
            energy = float(np.sqrt(np.mean(np.square(spec[sel]))))
            db = 20.0 * np.log10(max(energy * norm, 1e-7))
            # Fast rise, slow fall reads better than raw frame-to-frame values.
            coeff = 0.55 if db > self._spectrum[i] else 0.12
            self._spectrum[i] += (db - self._spectrum[i]) * coeff

    # ---------------------------------------------------------------- process
    def process(self, x: np.ndarray) -> np.ndarray:
        """Run one block.  ``x`` is (frames, channels)."""
        with self._lock:
            y = np.asarray(x, dtype=np.float64)
            if y.ndim == 1:
                y = y[:, None]
            if y.shape[1] != self.channels:
                self._configure(self.fs, y.shape[1])

            self.in_peak = float(np.abs(y).max()) if y.size else 0.0

            if self._bypass:
                y = self._apply_fade(y * self._master)
                self._analyse(y)
                self.out_peak = float(np.abs(y).max()) if y.size else 0.0
                return y.astype(np.float32, copy=False)

            self._refresh_coeffs()
            self._preamp_target_lin = _db_to_lin(self._target_preamp)

            # Preamp, ramped so preset changes do not step the level.
            ramp = np.linspace(
                self._preamp_lin, self._preamp_target_lin, y.shape[0], dtype=np.float64
            )
            self._preamp_lin = self._preamp_target_lin
            y = y * ramp[:, None]

            y, self._zi = sosfilt(self._sos, y, axis=0, zi=self._zi)

            if self._virtualizer:
                y = self._virtualize(y)

            if self._leveler:
                y = self._level(y)
            else:
                self.leveler_db = 0.0
                self._lev_gain += (1.0 - self._lev_gain) * 0.1

            y = self._soft_limit(y * self._master)
            y = self._apply_fade(y)

            self._analyse(y)
            self.out_peak = float(np.abs(y).max()) if y.size else 0.0
            return y.astype(np.float32, copy=False)
