# Podcast Magic

Four Hindenburg chores, done on your own Mac instead of in Google Colab:
transcribing the session's audio pool, muting everything nobody says,
showing the transcription as a readable script, and carrying a
transcription from an uncut session into a hand-edited one. One window,
one session file.

*[Suomenkielinen README](README.fi.md)*

* **Transcription runs on the GPU.** Whisper through Apple's MLX, which means
  Metal. No upload, no runtime disconnecting halfway, no Drive mount.
* **The session is the format.** Every tool reads and writes the same
  `.nhsx`. Words go into the audio pool with their timings; the silencer
  reads them back out and cuts the tracks.
* **Nothing is overwritten.** Every run writes a new file next to the source,
  and an existing result becomes `… v2`, never a replacement.

## Quick start

macOS, and [uv](https://docs.astral.sh/uv/). Cold clone to a running window:

*(Released packages are built for macOS, Windows and Linux. Metal
acceleration is Apple Silicon only — elsewhere the engine is
`faster-whisper` on the CPU, and on Linux the interface opens in a
browser rather than a native window.)*

```
git clone https://github.com/ollisulopuisto/podcast
cd podcast
brew install ffmpeg
uv sync --all-packages --extra mlx
uv run podcast-magic ~/Podcast/episode8/
```

That opens `http://127.0.0.1:8741/` in your browser. Add `--gui` for a
native window instead.

Three ways to say which session:

```
uv run podcast-magic                     # newest .nhsx in the current folder
uv run podcast-magic "episode 8.nhsx"    # this one
uv run podcast-magic ~/Podcast/episode8/ # newest .nhsx in that folder
```

### Two things about `uv sync` here

**Run it from the repository root, and pass `--all-packages`.** This app is
one member of a uv workspace, next to autoraffkat, automixer and the shared
`packages/speechmix`. That has two consequences worth knowing before they
confuse you:

* `uv sync --extra mlx` at the root installs **no engine at all** — the extra
  belongs to a member, not to the workspace, so there is nothing for it to
  match and nothing is said about it.
* `uv sync` *inside* `apps/podcast-magic` syncs that one member and
  **uninstalls the other members'** dependencies from the shared environment.

`uv run podcast-magic` works from anywhere in the tree; only `uv sync` cares
where you are.

**Pick your engine with the extra.** `--extra mlx` on Apple Silicon,
`--extra faster` on an Intel Mac. Both together is fine —
`--extra mlx --extra faster` is what CI installs — and then the engine picker
in the window has something to pick between.

## Use

The loop:

1. Record and lay out the session in Hindenburg. Save.
2. **Transcribe** — writes `episode 8 litteroitu.nhsx`.
3. Open that in Hindenburg if you want to read it, or go straight on.
4. **Silence** — writes `episode 8 litteroitu vaimennettu.nhsx`.
5. Open it in Hindenburg. Every gap is a muted region you can un-mute.

**Or one button.** The *Whole chain* tab runs transcribe, silence and
[automixer](../automixer/README.md) in order, each reading the session the
previous one wrote, and ends with `episode 8 litteroitu vaimennettu automixer.wav`.
Each stage is a checkbox and the choice is remembered, so a rough cut you have
already transcribed can start from silence, and a session you only want mixed
can skip both. The stages use the settings last saved in the Transcribe and
Silence tabs; the chain has no knobs of its own, apart from the loudness
target.

Automixer is run as a command, not imported: it brings mlx and pedalboard
along, and the packaged app does not need them. It is found on `PATH` or, in
a development checkout, in the same environment (`uv sync --all-packages`). If
it is missing the mix stage is greyed out, and a chain that includes it is
refused before anything runs, not after an hour of transcription.

The same chain without the window, as one command:

```
uv run podcast-magic ~/Podcast/episode8/episode\ 8.nhsx --chain
uv run podcast-magic episode\ 8.nhsx --chain --steps silence,mix --lufs -18
```

`--steps` takes any of `transcribe,silence,mix` (default: all three). The
settings are the ones last saved in the tabs, same as the button.

## Transcription engines

| Engine | Where it runs | When |
|---|---|---|
| `mlx-whisper` | Apple GPU, via Metal | **default on Apple Silicon** |
| `faster-whisper` | CPU, int8 | Intel Macs, or a second opinion |
| `orukeet` | Orukeet native Metal/CUDA/CPU runtime | Local alternative; requires its installation receipt and CTC alignment |
| `parakeet-ultra` | Moondream Photon on a supported GPU | Ultra model on NVIDIA GPUs |

Both Whisper engines return word timings directly. Orukeet returns segment
timings, so Podcast Magic requires torchaudio CTC alignment before it writes
words to the session. Parakeet Ultra requests word timings from Photon. Ultra
is intended for GPU inference; on a local Mac, use MLX Whisper or Orukeet.

`faster-whisper` is what the Colab notebook used, and CTranslate2 has no
Metal backend at all — on a Mac it runs on the processor, so
`--compute_type auto` never finds a GPU to use. MLX runs the same model on the
GPU with no conversion step.

Whisper and Ultra produce word-level timings, which is the only output that matters: a
`.nhsx` transcription is a list of `<w>` elements with a start and a length,
and the silencer's whole decision is built from them. The notebook's
`--max_line_width` and `--max_line_count` only ever shaped subtitle files and
are gone.

Model weights are not bundled. The first run downloads the model from Hugging
Face — about a gigabyte for `large-v3-turbo` — and it stays in your cache
after that.

### Filler words are on purpose

Whisper tidies speech up unless told not to. The notebook turned that off
with `--suppress_tokens "" --suppress_blank False`, and so does this, because
"um" and "you know" are speech: leave them out and the silencer mutes the
half-second where somebody was clearly talking.

### Word starts: Whisper is early, and there is a correction

Whisper's word start is an estimate from its attention, and measured against
word starts marked by hand on the waveform (15 words, one speaker) it is early
almost every time: median 87 ms, from 118 ms late to 557 ms early, and for
about one word in a hundred 1.0–2.5 s early. After a pause the median is
263 ms. No constant fixes that.

**Correct word starts** (off by default) runs a forced aligner after the
transcription: torchaudio's `MMS_FA`, which fits the *text* to the audio in 20 ms
frames and knows Finnish. On the same 15 words its median error is 28 ms
against Whisper's 117 ms, and it is the one that was right in the four words
listened to that Whisper had 1.0–2.5 s early. It reads Whisper's saved JSON,
so turning it on does not transcribe again, and its result has its own cache
file (`<name>.<fingerprint>.align-ctc1.json`) next to the transcript.

What it is not: the word *ends* are not measured, so a word keeps the longer of
the two ends. Drift over a long recording, other speakers and the Colab GPU
path are not measured either.

The packaged app has what it needs. From source it is an extra; either way the
first run downloads about 1.2 GB of weights:

```
uv run --package podcast-magic --extra align podcast-magic
```

The figures above were measured with torchaudio 2.8; the locked version is 2.11
and they have not been repeated with it. The option is greyed out in the transcribe tab, with this command, when torch is
missing, and a run with it on stops before transcribing anything rather than
quietly doing nothing. `scripts/ab/ctc_align.py` measures the aligner against
your own hand-marked starts with the same code.

## The silencer

Speech intervals come from the transcription, not from a level threshold. A
word's timestamp is **file** time; a region says where in the file it starts
(`Offset`) and where on the timeline it sits (`Start`), so the word lands at
`Start + (s - Offset)`. Each region is converted separately, because the same
file can appear on the timeline more than once.

Four controls:

* **Tail** — how much speech is kept either side of a word. A word's timestamp
  is its edge, and speech cut exactly at the edge sounds cut.
* **Shortest gap** — pauses below this are not closed. Gaps between words are
  tenths of a second; muting each one makes the track click all episode.
* **Level check** — when microphones bleed, Whisper hears the other person on
  this track too and writes their words down as yours. Level tells own speech
  from bleed. Text cannot — the two transcriptions are not even the same
  string, so there is nothing to match.
* **Margin to loudest** — which track a word belongs to. See below.

The level check decodes every track, so it runs in the job, not in the
estimate under the sliders. The estimate says so.

### One room, and every microphone hears everyone

A threshold on its own cannot do this. In a quiet studio with good
microphones the bleed is not quiet — it is *quieter*, and only relative to
the microphone the speaker is sitting at. Measured on a real session:

* both microphones cross the threshold **41 % of the time**,
* but the bleed is a median **12.8 dB** below the same speech on its own
  microphone.

So the discriminator is not level, it is the **difference between tracks at
the same instant**. Absolute level moves with every microphone's preamp; the
gap between tracks does not. A word stays on the track where it is loudest,
and on any track within **Margin to loudest** of that.

It is a margin rather than winner-takes-all on purpose. 6 dB leaves about
6.8 dB of the measured 12.8 dB gap, so genuine overlap — interruptions,
laughter, the sounds that make a conversation a conversation — survives,
while bleed does not. A hard "one speaker at a time" rule would cut exactly
those. Set the margin to zero to turn the comparison off; that is off, not a
zero-decibel band.

A word whose level could not be measured on some track is never dropped on
that track's account: not knowing is not a decision to mute. Same rule as a
missing file. And with one track there is nothing to compare, so the
comparison does not run and says so in the log.

This is the same decision, from the same measurement, as `duck_dominance_db`
in autoraffkat — where it drives ducking rather than muting.

### Learning the threshold from your own muting

The preset **Learn from my own muting** (or the checkbox *Learn the threshold
from hand-muted stretches*) replaces "noise floor + sensitivity" with what you
have shown the program. Open the transcribed session in Hindenburg, mute the
stretches in the first minute or two where nobody talks, save, and run. For
each track the program measures the level of its muted stretches, in windows
as long as a word, and uses a high percentile of that (90th, plus 1 dB) as
the threshold: a word quieter than the track's own muted material is not
speech.

Muted stretches are never one number. They hold room noise, the other
person's bleed — and coughs, laughs, a chair. A maximum would be the cough
and silence nothing but shouting; a percentile ignores the rare spikes as long
as they are under a tenth of the muted time. A threshold that lands at the
level of the track's unmuted speech (its quietest quarter, within 3 dB) is
refused with the reason in the log, because it means speech was muted by
mistake and the result would cut everything. A track with under 3 s of muted
audio, or none, runs on the usual rule and says so. A session with no muted
stretch at all stops with an explanation instead of running as if it had
learned something.

**Also mute the stretches where only somebody else talks.** With at least ten
such words on a track, and ten of the owner's, the program learns for each
microphone who is speaking, from the level of the word and how much of every
other person leaks into that microphone. That replaces the threshold and
"Margin to loudest" for the track, so a loud and a quiet microphone no longer
share one limit. Words you left open in the edited part always stay. The log
says for each track whether this was learned, and why not if it was not. It
has been measured on constructed conversations, not yet on a real session, and
it gets worse if the leak grows later in the recording. The method follows
[CleanSlate](https://github.com/Today20092/podcast-bleed-reducer) (MIT).

Stretches you muted by hand stay muted: words Whisper heard inside them do not
open them again. The numbers (90, 1 dB, 0.3 s windows, 3 s, 3 dB) are taste,
not measurements, and live in `silence/calibrate.py`; check the log of the
first real session.

### Sidechain: what the other tracks tell

Your edits say more than the muted stretches alone. Only the time up to the end
of your last muted region counts as edited. Inside it, two things are read off
the other tracks:

* **Muted while someone else speaks.** When track B is muted and track A has an
  unmuted word at the same moment, B's level there is bleed. It raises B's
  threshold (the same 90th percentile, needs 4 windows or more), and the
  difference between A's and B's level becomes B's *dominance margin*: B opens
  only when it is within that many dB of the loudest track.
* **Not muted while someone else speaks.** B's unmuted words are speech even
  when A talks too, so B's threshold is never set above the quietest of them
  (minus 0.5 dB). Overlapping speech stays in.

The margin is the midpoint of the 95th percentile of B's speech gaps and the
10th percentile of its bleed gaps. If the two overlap, the speech side wins
(speech gap + 1 dB) and the log says `erotu`. A track with no bleed evidence
gets no margin. The log lists threshold, margin and what was clamped for each
track.

## When the script view's cursor sticks

Hindenburg has two views on the same transcription. The timeline draws the
words inside their region, so no mapping is needed — the word is where the
region is. The script view is a standalone document, and to follow the
playhead it has to build a time index. **An index that fails to build points
at the beginning**, which is exactly the symptom.

The format is not documented, so the tool measures rather than guesses:

```
uv run podcast-magic --inspect "episode 8 litteroitu.nhsx"
```

or the **Check the transcription** button in the transcribe panel. It reports,
per pool file, four things that could break a time index:

* **backwards** — a word starting before the previous one. Whisper emits
  these when a temperature fallback moves timestamps at a segment boundary.
  A binary search over a list that is not sorted does not return an error; it
  returns the wrong position, often the first.
* **overlap** — a word starting before the previous one ends.
* **empty** — zero or negative length.
* **outside_regions** — a word in the transcription that no region puts on
  the timeline. Trimming the head of a region in Hindenburg leaves the
  trimmed speech in the transcription: the timeline view does not draw it and
  looks right, the script view shows it and cannot agree with the transport.

Two more are reported as notes rather than defects, because they are suspects
and not measurements: everything in one `<p>`, and every word `sp="UU"`.

The writer now prevents the first three by construction — words are sorted,
overlaps are resolved by shortening the earlier word (never by moving the
later one, since the start time is what the cursor matches), and lengths have
a floor. **Split into paragraphs** is on by default and can be turned off, so
the same session can be run both ways and compared; the model fingerprint
includes the setting, so the second run really re-runs.

What would settle it: a `.nhsx` where Hindenburg's own transcription drives
the script view correctly. Its structure is the ground truth for `<p>` and
for what `sp` should contain.

## Reading a session without Hindenburg

A `.nhsx` is XML and its audio pool is WAV files on disk. As long as
something can read those two, the session is still listenable — with or
without the program it was made in, and with or without a licence for it.
`nhsx-render` is that something.

```
uv run nhsx-render "episode 8.nhsx"              # → episode 8.wav
uv run nhsx-render "episode 8.nhsx" --plan       # what would be heard
uv run nhsx-render "episode 8.nhsx" --json       # the same, for a program
uv run nhsx-render "episode 8.nhsx" --inspect    # what the format contains
```

It reads region geometry, mute, level, fades and pan — and nothing else. No
EQ, no compression, no Hindenburg voice profiles. That is a deliberate
floor, not a to-do: it means `--plan` never opens an audio file at all, so
an hour-long session is planned in milliseconds. A previewer that has to
render first is a previewer nobody presses space on.

The render itself never holds the programme in memory. It goes 30 seconds at
a time, straight to the file, and decodes only the piece of each source it
needs — so an hour of session costs about as much memory as a minute of it.
Nothing is overwritten: an existing `episode 8.wav` becomes `episode 8 v2.wav`.

### As a download, with nothing installed

`nhsx-render` is also published as a single binary with ffmpeg inside it, in
the `quicklook-v*` releases. No Python, no uv, no this repository:

```
tar xzf nhsx-render-macos-*.tar.gz
xattr -d com.apple.quarantine nhsx-render
./nhsx-render "episode 8.nhsx"
```

It ships alongside **NHSX Viewer.app**, which opens the same sessions — and
puts the same view in Finder's preview. The release workflow signs both apps
with Developer ID, but does not notarise them. See `viewer/README.md` for
the Viewer app's first-launch steps.

### One caveat worth knowing

Region geometry and mute are certain — this tool has read and written them
from the beginning. **Level, pan and fades are not.** Their attribute names
are plausible guesses, because no session in this repository has ever had a
fader moved in it, and the format is not documented.

So the tool tells you when it meets something it cannot read, rather than
mixing on quietly at the wrong level:

```
Huom: istunnossa on attribuutteja joita tämä ei lue: Volume.
```

`--inspect` is how that gets settled. Point it at a real session where the
levels, pans and fades **have** been set, and it reports every attribute in
the file with example values — because "Gain" does not tell you whether it
is decibels or a factor, and the value does. One such file turns the guess
into a measurement.

## Building the app

```
uv run python scripts/build_app.py --dmg
```

PyInstaller bundles the code, a static `ffmpeg` and the engines: all of them on
a Mac, faster-whisper and the word aligner elsewhere. It runs in an environment
of its own with only this app's dependencies, so what the app declares is what
it ships. The result is `dist/Podcast Magic.app`. To check that the engines made
it in, without downloading a model:

```
"dist/Podcast Magic.app/Contents/MacOS/podcast-magic" --selftest-engines
```

## Adding a module

A module is four things: a key, a name, an `APIRouter`, and one `mod_*.js`
that registers a panel. `modules.py` lists them; the shell and the server do
not change. The shell owns the session picker and the job queue, so a new
module inherits both.

The intended fifth is [automixer](https://github.com/ollisulopuisto/automixer)'s
speech chain. `nhsx/pipeline.py` already exposes the session in the shape that
chain expects — a track with a speaker and a list of spans on the programme
timeline — so the work left is the chain itself, not the plumbing.

## Layout

```
src/podcastmagic/
  __main__.py  gui.py  server/      the shell: window, server, static UI
  jobs.py                           one background job at a time, with progress
  nhsx/                             the session format — shared by every module
    mix.py  render.py  cli.py       the session as sound: nhsx-render
    prospect.py                     what the format actually contains
  transcribe/  backends/            Whisper: one interface, several engines
  silence/                          speech intervals, region splitting
  script/                           the transcription as readable markdown
  merge/                            a transcription carried between sessions
  modules.py                        the registry
```

The `.nhsx` data model itself is written down in
[docs/hindenburg-session-spec.md](docs/hindenburg-session-spec.md) — the
document `nhsx/read.py` grew out of.

Code, comments and docstrings are in Finnish; the interface and the
documentation are in Finnish and English.

## Licence

MIT.
