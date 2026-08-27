# Aura EQ

A ten-band graphic equaliser for Windows, with a surround virtualizer and a
volume leveler. Real DSP, not a mock-up — the sliders drive an actual biquad
cascade running on live audio. OLED-black throughout.

![Equalizer page](docs/equalizer.png)

## Features

| | |
|---|---|
| **10-band EQ** | 32 Hz – 16 kHz on ISO octave centres, ±12 dB, RBJ peaking biquads |
| **Presets** | DS Mode, Game, Movie, Music, Voice and three Custom slots — renameable, persisted, individually resettable |
| **DS Mode** | A fixed profile: the tuned curve is displayed as a waveform with no adjusters, and cannot be edited or reset |
| **Surround virtualizer** | Mid/side widening with a delayed side tap; bass below 180 Hz stays centred |
| **Volume leveler** | Slow AGC toward −19 dBFS, +12/−9 dB of range, fast down / slow up |
| **Preamp** | ±12 dB trim ahead of the EQ so boosts do not clip |
| **Live analyser** | Per-band spectrum drawn behind the curve, plus the true computed response |
| **Metering** | Input/output peak meters with hold |
| **Equalizer APO export** | Write the curve out for genuine system-wide processing |
| **Endpoint routing** | Pick the capture tap and the render device independently; collisions are detected and a working pairing suggested |
| **OLED theme** | True `#000000` canvas — those pixels are genuinely off — with depth from hairline borders, glass edges and accent bloom rather than lifted greys |
| **Game mode** | Lowest-latency profile: 128-frame blocks, 10 ms cushion, WASAPI exclusive output where the endpoint allows it — about 30 ms end-to-end, measured |
| **Jitter buffer** | Self-priming cushion between the two device clocks, with concealed dropouts and a Low/Balanced/Safe latency trade-off |

Every preset stores its own curve *and* both toggle states, so switching
profiles restores a complete listening setup.

![DS Mode](docs/ds-mode.png)

**DS Mode** is a fixed profile. It presents its response as a waveform — no
handles, no band tracks, nothing to drag — and the EQ, preamp, Default and
Flatten controls are all inert for it. The surround virtualizer and volume
leveler stay live, since those are separate processing stages rather than part
of the curve. The Custom slots are there to shape your own.

DS Mode also runs its own accent palette — neon yellow instead of cyan — so
it is obvious at a glance which mode is engaged. A preset declares this with
its `accent` field; see `theme.ACCENT_SCHEMES`.

## Running it

### From source

```bash
run.bat
```

First launch creates `.venv` and installs dependencies; afterwards it just
starts the app. Requires Python 3.10+ (built and tested on 3.14) and
Windows 10/11.

### Building the executable

```bash
build.bat
```

No Python installation is needed to run the result. Two variants are produced:

| Build | What it is | Use when |
|---|---|---|
| `dist\AuraEQ\AuraEQ.exe` | Folder build — the exe **needs the `_internal` folder beside it** | Installed somewhere permanent, and for Start-with-Windows: it starts fastest |
| `dist-portable\AuraEQ.exe` | One self-contained file, ~92 MB | Copying to another machine or a USB stick |

The folder build is not a single file on purpose: a one-file exe unpacks its
whole bundle to a temp directory on *every* launch. Moving that exe out of its
folder on its own gives `Failed to load Python DLL ... python314.dll` — take the
portable build instead when you want something you can move around freely.

### Logs

A windowed build has no console, so everything goes to
`%APPDATA%\AuraEQura.log` — startup steps, the resolved devices, whether
the engine started, and any unhandled exception or Qt warning. It is the first
place to look if the app does not appear.

### Only one instance runs

The lock is a named mutex, and the "show the window" request is a named event.
Both are released by Windows when their owner dies. An earlier version used a
local socket for this, which was a mistake: a named pipe orphaned by a killed
process still *accepts* a connection and then says nothing, so every later
launch concluded another instance was live and quietly exited — the app became
unlaunchable until the stale pipe went away.

## Tray, autostart and background running

Aura is tray-resident. The behaviour is configured on **Home → Startup and
tray**:

| Setting | Effect |
|---|---|
| Start processing on launch | Begins equalising immediately, no button press. On by default. |
| Close to the notification area | The window's X hides it and processing continues. Use **Quit** on the tray icon to actually exit. |
| Start with Windows | Registers a per-user login entry (no admin rights) that launches with `--tray`. |

`AuraEQ.exe --tray` starts with no window at all — just the tray icon, with
processing already running. That is what the login entry uses.

Launching a second time doesn't start a rival engine fighting for the same
endpoints; it surfaces the instance already running.

While hidden, the meter loop stops painting — the engine runs on, but no time
or GIL is spent on meters nobody is looking at. Engine errors become tray
notifications rather than modal dialogs, so a problem at sign-in doesn't put a
dialog in front of you before you've logged in properly.

## Audio sources

The engine renders processed audio to an output device you choose, and can be
fed from three places:

- **System audio** — a WASAPI loopback tap on a render endpoint you choose.
  Needs a two-endpoint setup; see below.
- **Audio file** — decodes and resamples a local file, then loops it through
  the chain. The quickest way to audition a curve.
- **Pink noise** — reads flat per octave, so the curve you set is the curve
  you hear.

### Setting up System audio mode

A loopback tap captures everything rendered to an endpoint — *including Aura's
own output*. Capture and render on the same device and the app re-processes its
own audio and regenerates, so Aura refuses that pairing rather than howling at
you.

System audio mode therefore uses **two** endpoints, both chosen on the Devices
page:

1. **Capture source** — the endpoint Aura taps. Applications play to whatever
   Windows has set as the *default playback device*, so the tap only hears them
   if it is that device.
2. **Output device** — where processed audio goes. Your headphones.

The working arrangement is to make the capture source a silent virtual device
and leave your headphones as the output:

| | |
|---|---|
| Windows default playback | a virtual cable |
| Aura capture source | the same virtual cable |
| Aura output device | your headphones |

Applications play into the cable, Aura taps it, processes, and sends the result
to your headphones.

Three kinds of endpoint can serve as the tap:

- **A dedicated virtual cable** — cleanest. [VB-Cable](https://vb-audio.com/Cable/)
  is the usual free choice.
- **A virtual endpoint you already have** — Steam, OBS, NVIDIA Broadcast and
  similar register their own. Aura tags these **virtual** in the list.
- **A physical output with nothing connected** — an unused headphone jack or a
  monitor without speakers works and installs nothing. Be sure it really is
  silent, or you will hear the unprocessed audio alongside the processed.

When the current pairing collides, the Devices page names a specific endpoint
that would work on your machine and offers **Apply this** to switch to it. The
**Windows sound settings** button opens the page where you set the default
playback device.

Right-click any capture entry to **never suggest** it — useful when a virtual
device belongs to software you would rather not route audio through. Excluded
entries stay dimmed but remain selectable by hand, and the choice is remembered
in `%APPDATA%\AuraEQ\settings.json`.

### If you hear clicks or pops

System audio mode bridges two devices that run on **independent clocks** — the
one being captured and the one being rendered to. Neither is aware of the
other, so the buffer between them drifts and occasionally runs dry.

Aura handles this three ways:

- The output **fades in** over 180 ms whenever a stream opens, so hardware
  unmute clicks and the irregular first callbacks while WASAPI settles all
  land inside the ramp instead of arriving as an edge.
- The buffer **self-primes**: it renders silence until a cushion has built,
  rather than draining in lockstep with the producer. This matters because a
  WASAPI loopback tap emits nothing at all while its endpoint is idle, so
  without priming there is never any cushion to absorb jitter.
- A shortfall is **concealed** by ramping the last delivered sample down to
  silence and easing the next real block back in, instead of splicing in a
  block of hard zeros — a sub-millisecond dip rather than a step discontinuity,
  which is what actually makes a click audible.
- If the capture clock runs ahead, the buffer is **trimmed** so latency cannot
  creep upward without bound.

The **Buffer** control on the Home page sets the cushion:

| Setting | Block | Cushion | Measured end-to-end | Use when |
|---|---|---|---|---|
| Game | 128 frames | 10 ms | ~25–37 ms | Games and anything where delay is felt |
| Low | 256 frames | 32 ms | ~40–45 ms | Tight lip-sync with video |
| Balanced | 512 frames | 64 ms | ~81–85 ms | Default |
| Safe | 512 frames | 128 ms | ~176–180 ms | You still hear the occasional click |

### Why Game mode is not zero latency

It cannot be, and nothing in this design could make it so. The signal crosses
two devices running on independent clocks, and every stage costs time:

* the WASAPI loopback tap hands over a block at a time,
* the jitter buffer needs a cushion or it starves on the first hiccup,
* the render device buffers before the DAC,
* the DSP works a block at a time in each direction.

Game mode drives all four to the floor: the smallest block the callback can
keep up with, a 10 ms cushion, the lowest render latency PortAudio will grant,
and WASAPI **exclusive** output where the endpoint allows it — which bypasses
the shared mixer and takes roughly another 11 ms off. Exclusive is attempted
first and silently falls back to shared, because plenty of endpoints refuse it
(the Razer BlackShark used in testing is one). Note that while exclusive is
held, no other application can play to that output device.

The numbers above were measured, not calculated: a burst is injected into the
capture endpoint and a loopback tap on the output endpoint timestamps its
arrival, with the harness's own delay calibrated out by sending the same burst
straight to the output with Aura bypassed.

The trade is headroom and CPU. A 128-frame block at 48 kHz gives the audio
callback 2.67 ms to do its work; a 60-second soak with the full chain running
measured a worst case of 1.24 ms and no underruns — but that is 46% of budget
against 12% on Balanced. And at 375 callbacks per second instead of 94, the
packaged app draws about **15% of one core versus 4%** on Balanced.

So Game mode is not a free win. If clicks appear while a game is loading the
machine, or that CPU matters on your rig, Low sits in between at ~45 ms and
half the callback rate.

The Output card carries a live dropout readout naming **which stage** glitched:

| Counter | Meaning |
|---|---|
| `buffer` | The jitter buffer ran dry — raise the Buffer setting |
| `capture` | Windows dropped audio before Aura ever saw it — the capture endpoint or the machine is struggling |
| `output` | The sound card starved — raise the Buffer setting |
| `peak` | Slowest audio callback seen. Dropouts become likely as this approaches the block time (10.7 ms at 48 kHz) |

A single late block is concealed with a ~1 ms fade and playback continues; the
buffer only rebuilds its full cushion after four consecutive short reads. That
hysteresis matters — re-priming on every isolated hiccup would trade a 1 ms dip
for a full cushion of silence, which is far more audible than the glitch it was
meant to hide.

### The simpler route: Equalizer APO

[Equalizer APO](https://sourceforge.net/projects/equalizerapo/) installs inside
the Windows audio stack, so it needs no routing at all. **Home → Export curve…**
writes the active preset as an APO config; add `Include: AuraEQ.txt` to
`config.txt` and the curve applies to every application.

Only the ten bands and the preamp transfer — the virtualizer and leveler are
Aura's own processing stages and have no APO equivalent.

## Controls

| Action | Result |
|---|---|
| Drag a handle | Set that band |
| Shift + drag | Fine adjustment |
| Alt + drag | Disable the snap-to-zero detent |
| Double-click a handle | Zero that band |
| Scroll over a band | ±0.5 dB |
| ← → | Move between bands |
| ↑ ↓ | Adjust the focused band (Shift for 0.1 dB steps) |
| Right-click a preset | Rename or reset it |
| Right-click a capture device | Exclude it from suggestions |
| Ctrl+1 / 2 / 3 | Home / Devices / Equalizer |
| Ctrl+Space | Start or stop processing |

A dot beside a preset name means it no longer matches its shipped values;
**Default** restores them.

## How it is put together

```
aura/
  config.py        band centres, ranges, settings file I/O
  presets.py       preset model, factory curves, JSON persistence
  state.py         shared state; the single point pages read and write
  dsp/
    biquad.py      RBJ peaking design + magnitude response
    chain.py       preamp -> EQ -> virtualizer -> leveler -> limiter
    engine.py      output stream, loopback/file/noise sources, device list
    apo.py         Equalizer APO config generation
  ui/
    theme.py       palette and global stylesheet
    icons.py       inline SVG icon set, tinted and cached
    main_window.py frameless chrome, page stack, meter loop
    widgets/       EQ surface, preset rail, toggles, meters, nav
    pages/         home, devices, equalizer
```

### Theme notes

The canvas is pure `#000000` rather than the near-black most "dark modes"
use, because on an OLED panel a black pixel is an unlit pixel — lifting the
background to `#121212` lights the entire screen.

That constraint drives the rest of the design. Depth cannot come from stacked
grey elevations, so it comes from hairline borders, a glass highlight along the
top edge of each card, and cyan bloom around whatever is live: the response
curve, the focused EQ handle, the active preset's leading bar, the engaged
toggle. Panel fills are white at 3–8% alpha, which stays essentially black
while still separating a surface from the void.

Text is `#f2f6f7`, not pure white — at this contrast ratio pure white haloes
against black and is tiring to read.

### Signal chain notes

All ten bands are peaking filters rather than shelves at the extremes. A shelf
only reaches half its gain at its own centre frequency, which would leave the
drawn response sagging away from the outer handles — matching what the handles
promise matters more here than the last decibel of smoothness.

Band gains glide toward their target instead of snapping, so dragging a slider
does not click. Parameters are written from the UI thread behind a lock and
folded in at the top of each audio block. A soft-knee limiter sits at the end
of the chain, transparent below −1 dBFS, so boosted curves never hard-clip.

Blocks are 512 frames — about 10.7 ms at 48 kHz.
