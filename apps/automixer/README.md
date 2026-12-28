# 🎙️ Podcast Automixer

A modular, high-performance podcast assembly tool optimized for **Apple Silicon (ARM Macs)**. It uses **MLX** for GPU-accelerated signal processing and a parallelized DSP pipeline to deliver a transparent, professional sound.

## 🚀 Key Features

### 1. **Phase 1: Intelligent Spotting**
- **MLX-Accelerated Analysis**: Uses the Metal GPU to perform rapid RMS energy scans of your episode.
- **Natural Pause Detection**: Automatically identifies silences longer than 0.5s (skipping the first 50% of the episode) to suggest perfect ad insertion points.

### 2. **Phase 2: The shared speech chain**
The speech channel strip is **not automixer's own code**. It is
`packages/speechmix`, the pipeline shared with `autoraffkat` and
`podcast-magic`, so a fix measured in one of them lands in all three in the
same commit. `SPEECHMIX-INVENTORY.md` records what changed when the swap
happened, and `PIPELINE.md` is the stage-by-stage order.

- **The speech grid**: every speech track is one person's microphone, and an
  RMS envelope over all of them says who is talking when. Three stages read it
  and nothing else.
- **Cross-bleed removal**: two microphones in a room hear both people, and the
  same voice arriving twice a few milliseconds apart is a comb filter. The leak
  is linear, so it is estimated where only the other person speaks and
  subtracted everywhere — before the plug-in slot, because a generative
  plug-in destroys the linear relation that makes it possible.
- **Level rider**: a slow ride ahead of the compressors, driven by the grid
  rather than by the level — on two microphones, half of what is loud on a
  track is the other person.
- **Three bounded compressor stages** with a parallel dry/wet mix, a de-esser
  ahead of them, and a de-clicker calibrated on how often lip smacks actually
  occur.
- **Microphone ducking**: closes a microphone while its owner is silent, under
  the other person's speech. Not the same feature as the music ducking below.
- **Spectral Carving (Dynamic PEQ)**: analyzes the speech spectrum and carves
  those frequencies out of the music bus using FFT spectral subtraction.
- **Delicate Stereo Panning**: a subtle (±10%) spatial spread across speakers.
- **Sidechain Auto-Ducking**: GPU-accelerated *music* ducking triggered by the
  speech bus.

### 3. **Phase 3: Parallelized Production**
- **Multi-Core Loading**: Parallel track I/O using `ThreadPoolExecutor`.
- **Concurrent Bus Processing**: Speech and Music buses process simultaneously to saturate your CPU/GPU.
- **LUFS Normalization**: Final render is precisely normalized to **-16.0 LUFS** (ITU-R BS.1770-4) with 24-bit stereo depth.
- **True-peak ceiling**: -1.5 dBTP with oversampled detection. Sample peaks are
  not the ones that clip a converter or a lossy encoder — those fall between
  samples, and a limiter set to -1.0 dBFS measured -0.41 dBTP on the way out.

---

## 🛠️ Usage

### **The Unified TUI (Recommended)**
The easiest way to use the automixer is via the interactive dashboard:
```bash
autotui
```
*(Or `uv run python -m automixer.app` if running from source)*

**TUI Workflow:**
1.  **Audio Assets**: Select files from the current directory and mark them as `SPEECH` or `MUSIC`.
2.  **Signal Chain**: 
    - Toggle High-Pass filters (default 80Hz for speech).
    - Adjust Peak Tamer and Leveler thresholds.
    - Set the **Spectral Carve** strength (0.5 is recommended for transparency).
    - Scan for ad breaks and select your preferred spot.
3.  **Render**: Hit **"RENDER FINAL MIX"** to produce your high-fidelity stereo WAV.

### **One video file: `autovideo`**
Restores and levels the audio of a single video — dxRevive, then the shared
speech chain, to -16 LUFS with a true-peak ceiling. The picture is **copied
byte for byte**, never decoded or re-encoded.

```bash
autovideo "clip.mov" --edit --state dx.state   # once: pick the dxRevive model, saved to dx.state
autovideo "clip.mov" --state dx.state          # → "clip [-16 LUFS].mov" (or .mp4, see below)
autovideo "clip.mov" --state dx.state --param mix=60 --lufs -14
autovideo "clip.mov" --no-plugin               # levelling only, no restoration
```

A whole folder:
```bash
for f in ~/promo/*.mov; do uv run autovideo "$f" --state dx.state; done
```

| Option | |
|---|---|
| `-o PATH` | output file (default: `<name> [<lufs> LUFS].<ext>` next to the source) |
| `--lufs N` | target loudness (default -16) |
| `--plugin NAME\|PATH` | installed plug-in by name, or a path (default `dxRevive`) |
| `--no-plugin` | skip restoration |
| `--param NAME=VALUE` | plug-in parameter in its own units; repeatable |
| `--state FILE` | the plug-in's saved state (base64) |
| `--edit` | open the plug-in window first; the result is saved to `--state` |

**`dx.state` is needed on every run.** dxRevive publishes four parameters —
`mix` (0–100, default **50**), `input_gain`, `output_gain`, `bypass` — and the
model selector is not one of them: it lives only in the plug-in's opaque
state. Without `--state` the plug-in runs its default model at 50 % mix,
and says so.

**From Finder.** Select videos → right-click → Quick Actions → **Restore & Level Video Audio (dxRevive, -16 LUFS)**.
Install once (again only if the checkout moves):
```bash
uv run python -m automixer.finder_action
```
The action runs `src/automixer/autovideo_finder.sh` from this checkout with
`--state ~/Library/Application Support/autovideo/dx.state` (copied from the
repo's `dx.state` on first install, never overwritten after). Without that
file it refuses rather than run the default model. Each file ends in a
notification; output goes to `~/Library/Logs/autovideo.log`.

**iPhone clips.** An iPhone records two audio tracks: stereo AAC (marked
default) and a 4-channel APAC spatial-audio track that ffmpeg cannot encode.
The default track is processed and the other is **left out** of the output —
copied across, the spatial track is the one Apple players pick, and they
would play the unprocessed sound. The run prints which track it used and
what it left out. Several audio tracks with no single default is refused.

**Dolby Vision → `.mp4`.** ffmpeg 9's QuickTime (`.mov`) muxer never writes
the Dolby Vision configuration record; the mp4 muxer does, with
`-strict unofficial`. An iPhone DV 8.4 (HLG) clip lost the record as `.mov`
and kept it as `.mp4` with an identical picture hash, so a Dolby Vision
`.mov` gets an `.mp4` output by default. Asking for `.mov` with `-o` is
refused rather than written as flat HLG.

**What the numbers mean.** Each run ends with a line like
```
Measured -37.9 LUFS (mono), lifted +20.5 dB, limiter -4.5 dB, PSR 13.1 LU
```
The limiter figure is how much the true-peak ceiling had to take off after
the lift. On eight iPhone promo clips (sources -29 to -40 LUFS) it ranged
4.5–7.9 dB; the top of that range is worth a listen for flattened plosives.
A run that could not reach the target within the limiter budget warns.

**Speech layout.** Speech is processed as mono and written back in the
source layout (dual mono for stereo). The chain measures the *mean* of its
channels, BS.1770 sums their power — the same speech on both sides of a
stereo file measured -13.0 LUFS against a -16 target — so stereo is aimed
3 dB lower and measures the target in any BS.1770 meter.

**Sync.** ffmpeg moves each input's start to zero, and the processed WAV
always starts at zero, so an audio track that began after the picture would
come out early by exactly that much. It is put back at the source audio's
own offset, and the tests check it from the content (onset within 5 ms),
not from the metadata.

**Nothing is written** unless every check passes. It refuses:
- overwriting the source;
- more than two channels, or several audio tracks with no single default;
- a missing plug-in (`--no-plugin` is the explicit way to skip it);
- a plug-in that shifts the audio by more than 1 ms;
- a remux that changes the picture's container metadata — colour tags,
  `hvc1`/`hev1`, profile, size, HDR/Dolby Vision records. The message names
  what was lost.

Other tracks in the source (iPhone metadata tracks, timecode) are not copied.

### **The Automixer CLI**
The `automixer` command provides a powerful, zero-configuration way to mix your podcast. It features **Automatic Track Detection** based on filename keywords.

#### **Zero-Config Mix**
Run it in a folder containing your audio files, and it will automatically find and classify them:
```bash
automixer
```
*(Looks for all `.wav` and `.mp3` files in the current directory)*

#### **Auto-Detection Logic**
Files are classified as **MUSIC** if their filename contains any of these keywords:
`MUSIC`, `THEME`, `TUNNARI`, `MUSA`, `MUSIIKKI`, `TUNNUS`, `JINGLE`.
All other audio files are treated as **SPEECH**.

#### **Custom CLI Control**
Specify tracks and options explicitly:
```bash
automixer --speech mic1.wav mic2.wav --music theme_THEME.wav -o episode1.wav --target-lufs -14.0
```

#### **From a Hindenburg session**
Edit in Hindenburg, mix here:
```bash
automixer "episode.nhsx" --target-lufs -16
```
Cuts, fades and each region's clip gain come from the session; track faders
and pan do not (the chain sets levels). Music tracks keep their stereo and
fades, and are loudness-matched to speech. The mix lands beside the session
as `episode automixer.wav`. Plain audio files work as before.

**Available Options:**
- `tracks`: Positional arguments for audio files, or one `.nhsx` session (auto-detected if `--speech`/--music` not used).
- `--speech`: Explicitly specify speech tracks.
- `--music`: Explicitly specify music tracks.
- A track named `... MASTERED.wav` (in a Hindenburg session or a kuulas `tracks.json` folder) is finished audio: stereo, mixed with no chain, ducking or bed fitting. Its clips keep their levels against each other, and the whole track gets one gain that brings it to the speech. A clip you turned down stays down: the level is measured as if every clip's own gain were zero. If the peaks leave no room, the track stays quieter and a warning says by how much. Drawn volume curves are kept but not undone for the measurement. A kuulas folder has to say the clips' gains, `"clip_gains": [{"start_frame", "frames", "gain_db"}]` on the track (all gain already in the file); without it, or without speech, the level is not changed. Not accepted in a plain file list.
- `--output`, `-o`: Output filename (default: `final_mix.wav`).
- `--target-lufs`: Target loudness (default: `-16.0`).
- `--ad-spot`: Ad spot time in seconds.
- `--ad-duration`: Ad duration in seconds (default: `30.0`).
- `--no-cache`: process every speech track again. By default a speech track whose own stem, own speaker mask and chain settings (plug-in, its settings and version included) are unchanged since an earlier mix is taken from the cache instead of running the chain again; with de-bleeding on, the other microphones count too. Balance, music, mastered tracks and mastering always run. The cache is in `~/Library/Caches/automixer` on a Mac (`~/.cache/automixer` elsewhere), keeps up to 20 GB, oldest used first out. `AUTOMIXER_CACHE=0` turns it off, `AUTOMIXER_CACHE_DIR` moves it and `AUTOMIXER_CACHE_MAX_GB` sets the size.

Stages that read the speech grid, all off under `--minimal`:
- `--no-debleed`: keep the cross-bleed between microphones.
- `--no-rider`: skip the slow level ride ahead of the compressors.
- `--no-mic-duck`: do not close a microphone while its owner is silent.
  On by default; -9 dB sounded best in a listen against -6 and -15.
- `--mic-duck-db`: how far a closed microphone drops (default: the measured
  -9 dB, which is deliberately shallow — the benefit is in the timing).

These need two or more speech tracks at the mixer's sample rate; with one
microphone there is no grid to build, and each stage is skipped rather than
approximated.

- `--bed-under-speech-db FLOAT`: where the loudest 3 s of the music beds sits against the processed speech, dB, -30..+6; negative is quieter than the speech. Default +1 (just above it); a bed that sounds too loud next to the speech wants something like -9. The `beds:` line in the log shows what was applied.
- `--balance-speakers-max-db FLOAT` (0..60): how far the automixer may move a speaker's overall level towards the group's median. Every speech track is lifted to the same reference loudness before the dynamics (the chain's thresholds follow that target, so this cannot be skipped); this flag puts back the part of the difference you did not want levelled. `0` leaves your relative levels as they arrive, a large value levels the speakers fully (the default, unchanged). The `balance:` line in the log lists each speaker's measured level and the correction applied.
- `--balance-speakers-tolerance-db FLOAT` (0..30, default 0): speakers whose levels are already within this many dB of each other are left as they are.
- `--keep-music-level`: do not fit the music beds to the speech; give them the same gain change the speech got (processed minus raw level, measured gated like the `beds:` rule), so a music-to-speech balance made by ear survives. The track fader (`gain_db`) is not read: bake it into the stems if it should count. Not together with `--bed-under-speech-db`. The `beds:` line says `kept your levels` and the `bed` event has `mode` `keep`, `speech_raw_lufs` and `change_db`.
- `--deliver mp3|m4a|flac` (repeatable): also write the finished file beside the WAV, reopen it, decode it to the end and check its length, sample rate, channels, level and chapters. A file that fails is not left behind and does not replace an earlier one; the WAV is always kept, and the exit code is still 0, so read the text or the `delivered` event. Works for a stems folder and a Hindenburg session.
- `--deliver-kbps N` (32..320, default 256): the bit rate of the MP3 or M4A.
- `--chapters FILE`: chapters for the delivered files, Podcasting 2.0 JSON, times from the first sample of the mix. A malformed file, or a chapter after the end, stops the run before any mixing.
- `--events`: for a host such as kuulas. Besides the text lines (unchanged) print one line per event on stdout: `@@kuulas ` and a JSON object with `schema` and `event`: `progress` (`percent`, `message`), `track` (`index`, `total`, `name`), `stage` (`track`, `stage`, `state` = `start`, `done` or `skipped`; a stage is announced when the one before it is done, and de-bleeding is the one that can be `skipped`), `bed`, `balance`, `block`, `loud`, `mastered`, `delivered` (`path`, `format`, `ok`, `checks` = a list of `name`, `ok`, `detail`; `path` is `null` when `ok` is false, and `error` is there when no file could be made), `warning` and `done` (`path`). Fields may be added, never renamed; numbers JSON cannot hold (no balance limit) are `null`. Works for a stems folder and a Hindenburg session, not for the in-memory mixer used with a config file.

### **Utility Commands**
- **Analyze Ad Spots**: `autoanalyze <file> <output_spots>`
- **Launch TUI**: `autotui`

### **Running the tests**
```bash
uv sync        # installs the project, so `import automixer` resolves
uv run pytest
```
The tests import `automixer`, the installed package -- not a path relative to
the checkout. A bare `pytest` from the repository root will not find it, and
that is deliberate: importing through the checkout path is what hid a broken
package layout for as long as it did.

On anything that is not Apple Silicon, `mlx` has no Metal backend; add
`uv pip install "mlx[cpu]"` after `uv sync` to run them.

---

## 🏗️ Project Architecture & Signal Flow
For a detailed breakdown of exactly when processing happens, see **[PIPELINE.md](PIPELINE.md)**.

- `src/automixer/domain/`: Core DSP logic (Processors, Buses, Tracks).
- `src/automixer/domain/shared.py`: the seam to the shared **chain** — numpy
  in, numpy out, mlx on this side of it.
- `src/automixer/domain/room.py`: the seam to the shared **decision layer** —
  wav tracks with start times become the timeline shape the library asks for,
  and the grid, ducking, de-bleeding and rider mask come back. It contains no
  DSP of its own, on purpose.
- `src/automixer/analyzer.py`: MLX-based silence detection.
- `src/automixer/cli_mix.py`: Parallelized mixing engine.
- `src/automixer/app.py`: Textual-based TUI dashboard.

### **Choosing a plug-in**
`--speech-plugins` and `--music-plugins` take a path, or just a name or part
of one: `--speech-plugins dxRevive`. Case, dashes and `.vst3` don't matter, a
near miss (`dxrevise`) is matched, and the plug-in picked is printed. Without
a value the option lists the installed plug-ins. An ambiguous or unknown name
asks you to pick from a numbered list in a terminal, and stops with the list
otherwise. The check runs before anything is analysed.

### **On every track, or once for all voices**
Speech plug-ins run on every track. With `--speech-plugins-on-bus` (a checkbox in the
**Plugins** tab) they run once on all voices together, before the music is added: one run
instead of one per microphone. In return the voices sit in the middle instead of slightly
apart, everyone gets the same treatment, and per-track parameters are not used. The tracks
are levelled and the silent microphones closed first. With one microphone there is no
difference. Compare the two by ear before you settle on it.

To choose the tracks, tag them. Tracks with the same plug-in are summed and it runs once
on them; a track tagged alone gets its own run, and the rest get none (or
`--speech-plugins`, if given):

```bash
automixer "export folder" --track-plugin "Olli=earshot" --track-plugin "Tuija=earshot" \
  --track-plugin "Antto=earshot#2"        # #2: a run of its own
```

Here the plug-in runs before the levelling, as on a single track, and the summed tracks
are one voice from there on: one level, one place in the stereo picture. Mic bleed is
removed and the voices are brought to the same level first (`--balance-speakers-max-db`
limits that). For a kuulas folder or a Hindenburg session, on the command line.

### **Earshot**
[Earshot](https://github.com/ollisulopuisto/earshot) is an open restorer that can stand in
for dxRevive: `--speech-plugins earshot`. It listens to each track and settles on what
to repair, so it has no parameters and no window. Install it once (Apple silicon):

```bash
uv tool install --python 3.13 "earshot[dpdfnet,wpe,unipase] @ git+https://github.com/ollisulopuisto/earshot@947c8765e7680fb818b74dfdcd70868b416aa4db"
```

Allow one to four times each track's length; the first run also fetches over a gigabyte of
models. It does not run between 00:00 and 07:00 Helsinki time: a mix started then stops
with a message, and so does one still restoring at midnight. Tracks that were finished
are in the cache. For speech only, one microphone per file.

### **Plugin Parameters**
You can now control your plugins directly from the TUI. In the **Plugins** tab, use the following format:
`PluginName: param1=val1, param2=val2; NextPlugin: param=val`
- Separate multiple parameters with commas.
- Separate multiple plugins with semicolons.
- The app will match the name you type against the plugin's filename.

Per-track parameters win over those, for the speaker whose room needs more
(CLI `--track-params`, or the second field in the **Plugins** tab):
`panu/dxrevive: mix=50; kari/dxrevive: mix=25` — the track is matched by
part of its name, the plugin by part of its filename.

A plug-in's own state — dxRevive's **model** is not one of its parameters —
is chosen in the plug-in's own window: **Open plugin window (model)…** in the
Plugins tab. The TUI keeps it in the episode folder as
`automixer-plugin.json`. On the CLI, `--plugin-state FILE` takes that file,
an autoraffkat episode's settings (`*.autoraffkat.json`), or base64 text.

## 💻 Optimization for Mac
This project is built from the ground up to leverage:
- **Metal Performance Shaders**: Via the `mlx` library for FFTs and convolutions.
- **Accelerate Framework**: High-efficiency math operations on Apple Silicon.
- **Parallel I/O**: Taking advantage of fast NVMe storage on modern Macs.
