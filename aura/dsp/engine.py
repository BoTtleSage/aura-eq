"""Audio I/O.

One output stream pulls from a swappable source and runs every block
through the :class:`~aura.dsp.chain.Chain`:

* ``system``  - WASAPI loopback capture of whatever Windows is playing
* ``file``    - a local audio file, decoded and resampled on load
* ``noise``   - pink noise, for auditioning a curve with no other source

The system source needs the processed audio to leave on a *different*
endpoint than the one being captured, otherwise the loopback tap picks up
our own output and regenerates.  :func:`same_endpoint` catches that and
the engine refuses to start rather than howling at the user.
"""
from __future__ import annotations

import queue
import re
import threading
import time
from dataclasses import dataclass

import numpy as np
import sounddevice as sd

from .chain import Chain

BLOCK = 512                       # default; per-mode values below

# Capture-to-render cushion, in milliseconds. Bigger absorbs more clock
# jitter at the cost of latency.
BUFFER_MS: dict[str, int] = {"game": 10, "low": 32, "balanced": 64, "safe": 128}

# Frames per DSP block. Every block is one hop of latency on the capture
# side and one on the render side, so halving it removes ~2 blocks of
# delay -- at the cost of twice as many callbacks competing for the GIL.
BLOCK_FRAMES: dict[str, int] = {
    "game": 128, "low": 256, "balanced": 512, "safe": 512
}

# Device-buffer slack requested from PortAudio. "low" asks WASAPI for the
# smallest buffer it will give, which leaves no room for a GIL or GC pause
# in a Python callback.
OUTPUT_LATENCY_S: dict[str, float] = {
    "game": 0.004, "low": 0.012, "balanced": 0.025, "safe": 0.050
}

# Consecutive short reads before the jitter buffer rebuilds its cushion.
REPRIME_AFTER = 4

# Modes that try WASAPI exclusive output first. Exclusive bypasses the
# shared mixer and roughly halves render latency, but not every endpoint
# grants it -- notably some wireless headsets refuse outright -- so it is
# always attempted with a fall back to shared.
EXCLUSIVE_MODES = {"game"}

# End-to-end capture->output delay measured on the development machine
# with a wall-clock onset timer (shared-mode output). Indicative, not a
# guarantee: the floor is set by WASAPI's engine period, which varies by
# driver. Exclusive mode, where the endpoint grants it, takes ~11 ms off.
TYPICAL_LATENCY_MS: dict[str, int] = {
    "game": 30, "low": 45, "balanced": 85, "safe": 180
}


# --------------------------------------------------------------------- devices
@dataclass(frozen=True)
class DeviceInfo:
    index: int
    name: str
    hostapi: str
    channels: int
    samplerate: float
    default: bool


def _hostapi_names() -> dict[int, str]:
    return {i: h["name"] for i, h in enumerate(sd.query_hostapis())}


def _default_output_index(wasapi_only: bool) -> int | None:
    """Index of the current Windows default render endpoint.

    ``sd.default.device`` reports MME's default, which is a different index
    than the WASAPI endpoint we actually open, so ask the host API itself.
    """
    if wasapi_only:
        for api in sd.query_hostapis():
            if api["name"] == "Windows WASAPI":
                idx = api.get("default_output_device", -1)
                return idx if idx is not None and idx >= 0 else None
    try:
        idx = sd.default.device[1]
        return idx if idx is not None and idx >= 0 else None
    except Exception:
        return None


def list_output_devices(wasapi_only: bool = True) -> list[DeviceInfo]:
    """Output endpoints, WASAPI first -- those carry untruncated names."""
    apis = _hostapi_names()
    default_out = _default_output_index(wasapi_only)

    found: list[DeviceInfo] = []
    for i, d in enumerate(sd.query_devices()):
        if d["max_output_channels"] < 1:
            continue
        api = apis.get(d["hostapi"], "?")
        if wasapi_only and api != "Windows WASAPI":
            continue
        found.append(
            DeviceInfo(
                index=i,
                name=d["name"],
                hostapi=api,
                channels=int(d["max_output_channels"]),
                samplerate=float(d["default_samplerate"]),
                default=(i == default_out),
            )
        )
    if not found and wasapi_only:
        return list_output_devices(wasapi_only=False)
    return found


def default_output_device() -> DeviceInfo | None:
    devices = list_output_devices()
    for d in devices:
        if d.default:
            return d
    return devices[0] if devices else None


_ENDPOINT_NOISE = re.compile(r"\s*\[loopback\]\s*$", re.IGNORECASE)


def _normalise_endpoint(name: str) -> str:
    name = _ENDPOINT_NOISE.sub("", name or "").strip().lower()
    # MME truncates at 31 characters, so compare on a common prefix.
    return name[:28]


def same_endpoint(a: str, b: str) -> bool:
    na, nb = _normalise_endpoint(a), _normalise_endpoint(b)
    return bool(na) and bool(nb) and (na.startswith(nb) or nb.startswith(na))


# Ranked by how good a capture tap the endpoint makes. A dedicated cable
# beats a general "virtual" device, which beats something tied to another
# app's streaming feature.
_VIRTUAL_TOKENS: tuple[tuple[tuple[str, ...], int], ...] = (
    (("vb-audio", "vb audio", "cable", "voicemod", "virtual audio device", "vac"), 3),
    (("virtual", "synchronous"), 2),
    (("streaming", "loopback"), 1),
)


def _virtual_score(name: str) -> int:
    lowered = (name or "").lower()
    for tokens, score in _VIRTUAL_TOKENS:
        if any(token in lowered for token in tokens):
            return score
    return 0


@dataclass(frozen=True)
class CaptureInfo:
    """A render endpoint that can be tapped with WASAPI loopback."""

    index: int
    name: str            # cleaned, without the " [Loopback]" suffix
    channels: int
    samplerate: float
    default: bool        # is this the current Windows default playback device?

    @property
    def virtual(self) -> bool:
        """Virtual cables make the best capture taps: silent and always free."""
        return _virtual_score(self.name) > 0


def list_capture_devices() -> list[CaptureInfo]:
    """Every render endpoint Windows will let us tap, not just the default."""
    try:
        import pyaudiowpatch as pyaudio
    except ImportError:
        return []

    pa = None
    try:
        pa = pyaudio.PyAudio()
        try:
            api = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
            default_render = str(
                pa.get_device_info_by_index(api["defaultOutputDevice"])["name"]
            )
        except Exception:
            default_render = ""

        found: list[CaptureInfo] = []
        for info in pa.get_loopback_device_info_generator():
            clean = _ENDPOINT_NOISE.sub("", str(info["name"])).strip()
            found.append(
                CaptureInfo(
                    index=int(info["index"]),
                    name=clean,
                    channels=int(info["maxInputChannels"]),
                    samplerate=float(info["defaultSampleRate"]),
                    default=same_endpoint(clean, default_render),
                )
            )
        return found
    except Exception:
        return []
    finally:
        if pa is not None:
            pa.terminate()


def default_capture_device() -> CaptureInfo | None:
    devices = list_capture_devices()
    for device in devices:
        if device.default:
            return device
    return devices[0] if devices else None


def suggest_capture(
    output: DeviceInfo | None,
    captures: list[CaptureInfo] | None = None,
    ignored: tuple[str, ...] | list[str] = (),
) -> CaptureInfo | None:
    """Pick a capture tap that will not collide with the chosen output.

    A virtual cable wins when one exists -- it is silent, so nothing is lost
    by making it the Windows playback device.
    """
    captures = list_capture_devices() if captures is None else captures
    usable = [
        c for c in captures
        if not (output and same_endpoint(c.name, output.name))
        and not any(same_endpoint(c.name, name) for name in ignored)
    ]
    if not usable:
        return None
    return max(usable, key=lambda c: _virtual_score(c.name))


# ----------------------------------------------------------------- ring buffer
class RingBuffer:
    """Fixed-size FIFO between two independently-clocked audio devices.

    A capture callback and a render callback never tick in lockstep, so the
    fill level jitters and occasionally hits zero.  Handing back a block of
    hard zeros in that moment steps the waveform to silence and back, which
    is exactly what a click sounds like.  Instead a shortfall is concealed
    by ramping from the last delivered sample down to silence, and the next
    real block is ramped back up -- a sub-millisecond dip rather than an
    edge.  ``high_water`` bounds latency if the producer runs fast.
    """

    def __init__(
        self,
        frames: int,
        channels: int,
        fade: int = 64,
        high_water: int | None = None,
        target: int = 0,
    ) -> None:
        self._buf = np.zeros((frames, channels), dtype=np.float32)
        self._frames = frames
        self._channels = channels
        self._read = 0
        self._fill = 0
        self._lock = threading.Lock()

        self._fade = max(1, int(fade))
        self._high_water = high_water or frames
        self._target = max(0, int(target))
        self._last = np.zeros(channels, dtype=np.float32)
        self._starved = False
        self._short_streak = 0
        # Start primed: render silence until the cushion is built. A WASAPI
        # loopback tap emits nothing at all while its endpoint is idle, so
        # without this the consumer drains in lockstep with the producer and
        # the smallest jitter starves it.
        self._priming = True

        # Diagnostics, read from the UI thread.
        self.underruns = 0
        self.dropped = 0

    @property
    def fill(self) -> int:
        with self._lock:
            return self._fill

    def clear(self) -> None:
        with self._lock:
            self._read = 0
            self._fill = 0
            self._buf[:] = 0.0
        self._last[:] = 0.0
        self._starved = False
        self._priming = True
        self._short_streak = 0
        self.underruns = 0
        self.dropped = 0

    def write(self, data: np.ndarray) -> None:
        n = data.shape[0]
        if n == 0:
            return
        if n > self._frames:
            data = data[-self._frames :]
            n = data.shape[0]
        with self._lock:
            write_pos = (self._read + self._fill) % self._frames
            first = min(n, self._frames - write_pos)
            self._buf[write_pos : write_pos + first] = data[:first]
            if n > first:
                self._buf[: n - first] = data[first:]
            overflow = self._fill + n - self._frames
            if overflow > 0:
                self._read = (self._read + overflow) % self._frames
                self._fill = self._frames
            else:
                self._fill += n

    def read(self, frames: int) -> np.ndarray:
        out = np.zeros((frames, self._channels), dtype=np.float32)
        with self._lock:
            if self._priming:
                # Hand back silence without consuming, so the cushion can
                # actually accumulate instead of being drained as it arrives.
                if self._fill < self._target:
                    return out
                self._priming = False
                self._starved = True      # ease in at the resume point

            # Bound latency if the capture clock is running ahead of render.
            excess = self._fill - self._high_water
            if excess > 0:
                self._read = (self._read + excess) % self._frames
                self._fill -= excess
                self.dropped += excess
                self._starved = True      # ramp back in at the new position

            n = min(frames, self._fill)
            if n:
                first = min(n, self._frames - self._read)
                out[:first] = self._buf[self._read : self._read + first]
                if n > first:
                    out[first:n] = self._buf[: n - first]
                self._read = (self._read + n) % self._frames
                self._fill -= n

        if n:
            if self._starved:
                # Ease back in so the resume is not an edge either.
                k = min(self._fade, n)
                out[:k] *= np.linspace(0.0, 1.0, k, dtype=np.float32)[:, None]
                self._starved = False
            self._last = out[n - 1].copy()

        if n < frames:
            # Conceal the gap by decaying from the last sample handed out.
            k = min(self._fade, frames - n)
            ramp = np.linspace(1.0, 0.0, k, dtype=np.float32)[:, None]
            out[n : n + k] = self._last * ramp
            self._last[:] = 0.0
            self._starved = True
            self.underruns += 1
            # Only rebuild the whole cushion once starvation is clearly
            # sustained. Re-priming on a single late block would trade a
            # 1 ms dip for a full cushion of silence -- audible as a
            # dropout every time the producer hiccups.
            self._short_streak += 1
            if self._short_streak >= REPRIME_AFTER:
                self._priming = True
                self._short_streak = 0
        else:
            self._short_streak = 0
        return out


# --------------------------------------------------------------------- sources
class Source:
    samplerate: float = 48000.0
    channels: int = 2
    name: str = ""

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def read(self, frames: int) -> np.ndarray:
        return np.zeros((frames, self.channels), dtype=np.float32)

    @property
    def finished(self) -> bool:
        return False


class LoopbackSource(Source):
    """WASAPI loopback tap on the current default render endpoint."""

    def __init__(
        self,
        device_index: int | None = None,
        buffer_mode: str = "balanced",
        block: int = BLOCK,
    ) -> None:
        import pyaudiowpatch as pyaudio  # imported lazily; Windows-only

        self._pyaudio = pyaudio
        self._pa = pyaudio.PyAudio()
        if device_index is None:
            info = self._pa.get_default_wasapi_loopback()
        else:
            info = self._pa.get_device_info_by_index(int(device_index))
        self.name = _ENDPOINT_NOISE.sub("", str(info["name"])).strip()
        self._device_index = int(info["index"])
        self.channels = int(info["maxInputChannels"])
        self.samplerate = float(info["defaultSampleRate"])

        # Cushion absorbing the jitter between the capture and render clocks.
        self.block = int(block)
        ms = BUFFER_MS.get(buffer_mode, BUFFER_MS["balanced"])
        self.target = max(self.block * 2, int(self.samplerate * ms / 1000.0))
        self._ring = RingBuffer(
            frames=max(int(self.samplerate * 0.5), self.target * 4),
            channels=self.channels,
            fade=64,
            high_water=self.target * 3,
            target=self.target,
        )
        self._stream = None
        self.overflows = 0        # capture-side drops reported by WASAPI
        self.callbacks = 0

    @property
    def ring(self) -> RingBuffer:
        return self._ring

    def wait_prefill(self, timeout: float = 1.2) -> bool:
        """Let the cushion build before the render side starts pulling.

        A loopback tap on an *idle* endpoint never delivers anything, so
        waiting the full timeout there would just stall start-up for no
        gain -- bail out early once it is clear nothing is playing and
        let the ring prime itself when audio does arrive.
        """
        start = time.monotonic()
        deadline = start + timeout
        while time.monotonic() < deadline:
            if self._ring.fill >= self.target:
                return True
            if self._ring.fill == 0 and time.monotonic() - start > 0.25:
                return False          # endpoint is silent; nothing to wait for
            time.sleep(0.002)
        return False

    def _callback(self, in_data, frame_count, time_info, status):
        self.callbacks += 1
        if status:
            self.overflows += 1
        if in_data:
            block = np.frombuffer(in_data, dtype=np.float32)
            if block.size:
                self._ring.write(block.reshape(-1, self.channels))
        return (None, self._pyaudio.paContinue)

    def start(self) -> None:
        self._ring.clear()
        self._stream = self._pa.open(
            format=self._pyaudio.paFloat32,
            channels=self.channels,
            rate=int(self.samplerate),
            input=True,
            input_device_index=self._device_index,
            frames_per_buffer=self.block,
            stream_callback=self._callback,
        )
        self._stream.start_stream()

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop_stream()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        try:
            self._pa.terminate()
        except Exception:
            pass

    def read(self, frames: int) -> np.ndarray:
        return self._ring.read(frames)


class FileSource(Source):
    """A decoded audio file, resampled once to the output rate."""

    def __init__(self, path: str, samplerate: float, loop: bool = True) -> None:
        import soundfile as sf
        from scipy.signal import resample_poly

        data, file_rate = sf.read(path, dtype="float32", always_2d=True)
        if abs(file_rate - samplerate) > 1.0:
            from math import gcd

            g = gcd(int(round(samplerate)), int(file_rate))
            data = resample_poly(
                data, int(round(samplerate)) // g, int(file_rate) // g, axis=0
            ).astype(np.float32)

        self._data = data
        self.samplerate = float(samplerate)
        self.channels = int(data.shape[1])
        self.name = path
        self._pos = 0
        self._loop = loop
        self._done = False

    @property
    def duration(self) -> float:
        return self._data.shape[0] / self.samplerate

    @property
    def position(self) -> float:
        return self._pos / self.samplerate

    @property
    def finished(self) -> bool:
        return self._done

    def read(self, frames: int) -> np.ndarray:
        out = np.zeros((frames, self.channels), dtype=np.float32)
        total = self._data.shape[0]
        written = 0
        while written < frames:
            if self._pos >= total:
                if not self._loop:
                    self._done = True
                    break
                self._pos = 0
            take = min(frames - written, total - self._pos)
            out[written : written + take] = self._data[self._pos : self._pos + take]
            self._pos += take
            written += take
        return out


class NoiseSource(Source):
    """Pink noise -- a flat-per-octave reference for auditioning a curve."""

    def __init__(self, samplerate: float, channels: int = 2) -> None:
        self.samplerate = float(samplerate)
        self.channels = int(channels)
        self.name = "Pink noise"
        self._rng = np.random.default_rng()
        self._state = np.zeros((7, channels), dtype=np.float64)

    def read(self, frames: int) -> np.ndarray:
        # Voss-McCartney style pinking via a cascade of one-pole filters.
        white = self._rng.standard_normal((frames, self.channels))
        out = np.zeros_like(white)
        coeffs = np.array([0.99886, 0.99332, 0.96900, 0.86650, 0.55000, -0.7616, 0.0])
        amps = np.array([0.0555179, 0.0750759, 0.1538520, 0.3104856, 0.5329522, -0.0168980, 0.115926])
        state = self._state
        for n in range(frames):
            w = white[n]
            acc = np.zeros(self.channels)
            for k in range(6):
                state[k] = coeffs[k] * state[k] + w * amps[k]
                acc += state[k]
            acc += w * amps[6]
            out[n] = acc
        self._state = state
        return (out * 0.06).astype(np.float32)


# ---------------------------------------------------------------------- engine
class EngineError(RuntimeError):
    pass


class AudioEngine:
    """Owns the output stream and the active source."""

    def __init__(self, chain: Chain | None = None) -> None:
        self.chain = chain or Chain()
        self._stream: sd.OutputStream | None = None
        self._source: Source | None = None
        self._mode = "idle"
        self._device: DeviceInfo | None = None
        self._errors: queue.Queue[str] = queue.Queue()
        self._underruns = 0
        self.output_underflows = 0
        self.callback_max_ms = 0.0
        # Capture endpoints the user has excluded from recommendations.
        self.ignored_captures: tuple[str, ...] = ()
        self.buffer_mode: str = "balanced"
        # Whether the live output stream actually got exclusive access.
        self.exclusive = False

    @property
    def block_size(self) -> int:
        return BLOCK_FRAMES.get(self.buffer_mode, BLOCK)

    # -- state ---------------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._stream is not None and self._stream.active

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def device(self) -> DeviceInfo | None:
        return self._device

    @property
    def source(self) -> Source | None:
        return self._source

    @property
    def samplerate(self) -> float:
        return self._source.samplerate if self._source else 0.0

    def pop_error(self) -> str | None:
        try:
            return self._errors.get_nowait()
        except queue.Empty:
            return None

    # -- lifecycle -----------------------------------------------------------
    def start(
        self,
        mode: str,
        device: DeviceInfo | None = None,
        file_path: str | None = None,
        capture: CaptureInfo | None = None,
    ) -> None:
        self.stop()
        device = device or default_output_device()
        if device is None:
            raise EngineError("No audio output device is available.")

        if mode == "system":
            captures = list_capture_devices()
            if not captures:
                raise EngineError(
                    "WASAPI loopback capture is unavailable. Install PyAudioWPatch, "
                    "or use Audio file / Pink noise mode."
                )
            tap = capture or default_capture_device()
            if tap is not None and same_endpoint(tap.name, device.name):
                raise EngineError(
                    _conflict_message(tap, device, captures, self.ignored_captures)
                )
            source: Source = LoopbackSource(
                tap.index if tap else None, self.buffer_mode, self.block_size
            )
        elif mode == "file":
            if not file_path:
                raise EngineError("No audio file selected.")
            source = FileSource(file_path, device.samplerate)
        elif mode == "noise":
            source = NoiseSource(device.samplerate)
        else:
            raise EngineError(f"Unknown source mode: {mode!r}")

        out_channels = min(2, device.channels) or 1
        self.chain.prepare(source.samplerate, out_channels)
        self.chain.reset()
        self.chain.begin_fade_in()
        self._underruns = 0

        def callback(outdata, frames, time_info, status):
            if status:
                self._underruns += 1
                if getattr(status, 'output_underflow', False):
                    self.output_underflows += 1
            started = time.perf_counter()
            try:
                block = source.read(frames)
                if block.shape[1] != out_channels:
                    block = _fit_channels(block, out_channels)
                outdata[:] = self.chain.process(block)
            except Exception as exc:  # never let an exception kill the stream
                outdata[:] = 0.0
                self._errors.put(f"Audio callback error: {exc}")
            elapsed = (time.perf_counter() - started) * 1000.0
            if elapsed > self.callback_max_ms:
                self.callback_max_ms = elapsed

        wasapi = device.hostapi == "Windows WASAPI"
        latency = OUTPUT_LATENCY_S.get(self.buffer_mode, 0.025)

        # Ordered attempts: the first that opens wins.
        attempts: list[tuple[bool, object]] = []
        if wasapi and self.buffer_mode in EXCLUSIVE_MODES:
            attempts.append((True, sd.WasapiSettings(exclusive=True)))
        attempts.append(
            (False, sd.WasapiSettings(auto_convert=True) if wasapi else None)
        )

        try:
            source.start()
            if isinstance(source, LoopbackSource):
                source.wait_prefill()
        except Exception as exc:
            source.stop()
            raise EngineError(f"Could not open the capture tap: {exc}") from exc

        last_error: Exception | None = None
        for exclusive, extra in attempts:
            try:
                stream = sd.OutputStream(
                    samplerate=source.samplerate,
                    device=device.index,
                    channels=out_channels,
                    dtype="float32",
                    blocksize=self.block_size,
                    latency=latency,
                    callback=callback,
                    extra_settings=extra,
                )
                stream.start()
            except Exception as exc:
                last_error = exc
                continue
            self._stream = stream
            self.exclusive = exclusive
            break
        else:
            source.stop()
            self._stream = None
            raise EngineError(
                f"Could not open {device.name}: {last_error}"
            ) from last_error

        self._source = source
        self._device = device
        self._mode = mode

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        if self._source is not None:
            try:
                self._source.stop()
            except Exception:
                pass
            self._source = None
        self._mode = "idle"
        self.exclusive = False
        self.chain.reset()


def _conflict_message(
    tap: CaptureInfo,
    device: DeviceInfo,
    captures: list[CaptureInfo],
    ignored: tuple[str, ...] = (),
) -> str:
    """Explain the collision, then name a setup that actually works here."""
    lines = [
        f"Aura would capture and play on the same endpoint ({device.name}), "
        "so it would re-record its own output.",
        "",
    ]
    alternative = suggest_capture(device, captures, ignored)
    if alternative is not None:
        lines += [
            "Working setup on this machine:",
            f"  1. Set the Windows playback device to “{alternative.name}”.",
            f"  2. Capture source: {alternative.name}",
            f"  3. Output device: {device.name}",
            "",
            "Apps then play into the capture endpoint, and Aura sends the "
            "processed audio to your headphones.",
        ]
        if alternative.virtual:
            lines += [
                "",
                f"“{alternative.name}” is a virtual device, so nothing is lost by "
                "making it the Windows default.",
            ]
    else:
        lines.append(
            "Every capture endpoint is also your output. Install a virtual cable "
            "(VB-Cable), or use Equalizer APO for system-wide processing."
        )
    return "\n".join(lines)


def _fit_channels(block: np.ndarray, want: int) -> np.ndarray:
    have = block.shape[1]
    if have == want:
        return block
    if have == 1:
        return np.repeat(block, want, axis=1)
    if have > want:
        return np.ascontiguousarray(block[:, :want])
    pad = np.zeros((block.shape[0], want - have), dtype=block.dtype)
    return np.hstack([block, pad])
