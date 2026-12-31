# speechmix

The speech-mixing pipeline shared by `autoraffkat`, `automixer` and
`podcast-magic`. It turns samples into other samples and knows nothing about
any session format.

## The seam

The host gives the library **tracks with spans on a programme timeline** —
not FCPXML assets, not session rows. It is `timeline.py`:

```python
Track:
    path: str
    speaker: str      # whose microphone this is
    mono: bool        # always True for microphones
    bit_depth: int
    spans: [Span(programme_start, programme_end, file_offset)]
```

Within a span the mapping is linear, and that one formula is all the timeline
knowledge the pipeline needs:

```
file_time = span.file_offset + (programme_time - span.programme_start)
```

Everything downstream — ducking, cross-bleed removal, the level rider, the
programme ceiling — is that formula applied to something. Which is why the
seam matters more than it looks: while those functions read `item.placements`
instead, they were in the library but reachable by exactly one host, and
automixer went without all four.

Building a `Track` is the host's job and the only part that cannot be shared.
autoraffkat has `mix.track_of`; a host with one file at one offset builds a
`Track` with a single `Span`, which is automixer's whole conversion.

## Who is talking

`grid.py` turns raw microphone stems into the **speech grid** — one row per
microphone, saying when its owner is speaking and how loudly. Every masking
decision in the package reads it and nothing else, so a host that can build a
grid gets ducking, solo masks and the rider mask without writing any of them.

The decision is a *comparison across microphones*, not a threshold on one: on
a two-microphone recording half of what is loud on a track is the other
person. `SpeechGrid.speakers` is the view the masks read, and it exists
because they and this module described the same thing in two shapes that
nothing joined.

`rms.py` is the other way in, for a host that has a file rather than samples
in memory: ffmpeg decodes, the envelope is cached, and the decision layer
reads only the finished table.

## The second seam: decisions, not samples

`duck_envelopes()` returns `{speaker: [(time, dB)]}`. autoraffkat writes
those into FCPXML as Final Cut volume keyframes so the editor can still
change them; automixer has nothing downstream to write automation into, so it
multiplies the same curve into samples with `duck_gain`. Same
computation, two emissions, and the shapes are asserted to match — a duck
that depended on which host made it would be a different feature under one
name.

> Level decisions that come **after** the chain can be automation.
> Level decisions that come **before** it must be baked in.

Ducking is after. A level rider is before.

## The finished file

`delivery.py` turns a mix (a WAV) into what is published: MP3, M4A or FLAC,
with chapters. It writes under a partial name, decodes the file to its end,
compares it with the WAV (length, sample rate, channels, level, chapters) and
renames it only when everything matched. A failure is returned, not raised:
`Delivery.ok`, `checks`, `error`. An hour takes about 40 s on an M1 Max.

`tags` and `should_stop` are optional: names for the file, and a way to cancel
(`Stopped`, with nothing left behind).

An M4A whose first chapter starts later than zero gets a leading `–` entry,
because the format would otherwise stretch that chapter back to the start.

Chapters in the export and checking the finished file are ideas from
[Altered Audio Editor](https://github.com/geekcastradio/altered-audio-editor)
(GPL-3.0). No code was taken.

## The third seam: the plug-in's own window

`editor.py` is a child process, and both ends of it are here. A plug-in's
adjustable parameters are not its whole state: dxRevive publishes four, and
**the model selector is not one of them** — it lives in the plug-in's own
opaque state, reachable only through its own interface. `show_editor` is
main-thread-only *and* blocks until the user closes the window, so no host
with an event loop can call it in-process. The child's main thread is free,
and a plug-in UI that crashes takes only that process with it.

The parser is in the library with the child that feeds it, not in each host.
The protocol is line-delimited JSON, and it carries an intermediate
`opening` message saying whether the window came to the front — a host that
reads the first JSON line takes that for the result, and the state the user
just chose disappears without an error. One shape, one parser: `open_editor`
spawns and reads, `main` is what it spawns.

Plug-ins also print to stdout whenever they feel like it, so a line that is
not JSON is logged rather than fatal.

## Earshot in the plug-in slot

`earshot.py` runs [Earshot](https://github.com/ollisulopuisto/earshot) (Apache-2.0)
where a plug-in would go: `chain.load_pool("earshot:route")`. That is the one spec
accepted, because Earshot's own can name any plug-in file to load. It is a separate
install, on Apple silicon Macs:

```bash
uv tool install --python 3.13 "earshot[dpdfnet,wpe,unipase] @ git+https://github.com/ollisulopuisto/earshot@acaea7f9544342161a16e754747b7bb6e5688670"
```

An app can do it for the user: `earshot.state()` says `missing`, `old` (refused),
`outdated` (works, a newer one is recommended), `ready`, `unknown` (installed some other
way) or `unsupported`, and `earshot.install()` runs the line above, which also updates. It
takes `cancelled`, asked while it runs, and `heard`, which gets uv's lines. `VERSION` is
the version of `COMMIT`; raise `MIN_VERSION` with it only when older ones must be refused.

It wants one microphone per file, takes the track whole, and refuses a version
before 26.12.27.2. The first run fetches its models, over a gigabyte. The owner's
rule about the GPU is kept here, since Earshot does not keep it: no start between
00:00 and 07:00 Helsinki time, and a run still going at midnight is stopped.

The 1 ms shift rule for plug-ins does not fit it, so it has its own
(`MAX_SHIFT_MS`, measured on onsets instead of the envelope).

## The fourth seam: dxRevive's Mix as a slider

`mixlaw.py` lets a host move dxRevive's Mix without rendering again. Mix is
not `(1 - m)·dry + m·wet`: it is a gain-preserving crossfade with a steep
taper, dry weight `(1 - m)^2.37` and wet weight one minus that (50 % is already
80 % wet). So one 100 % render and the raw are enough for any setting:

```python
from speechmix import chain, mixlaw

wet = chain.apply_plugin(plugin, raw, rate)        # Mix 100 %, once
out = mixlaw.mix_blend(raw, wet, 0.25)             # the plug-in's 25 %, instantly
```

`mix` is the plug-in's percent divided by 100 and anything outside 0–1 is an
error. `wet_lag` moves a wet render that sits a few samples off the raw
(positive = late, as `chain.lag_samples`) before blending; the estimate is the
caller's, and whether such an offset is real is open (`SHARED-AUDIO.md` §3.11).
The law was measured on Studio 2 (seven levels, two windows, one speaker) and
checked on Studio at two points. The output of dxRevive is random from run to
run (−38 dB Studio 2, −25 dB Studio), so a slider from one render is more
consistent than separate renders per setting: every setting shares one
realisation of the noise.

The consumer is outside this repository (kuulas), which is why
`tests/test_workspace_agrees.py` lists `mixlaw` as an external-consumer
exception with its reason written out.

## Why the measurements live here

Every constant in this package came from measuring real material, and the
comment next to it says what was measured. The bugs this pipeline has had
were all silent — valid output, clean import, no exception, wrong result —
and the number is what lets the next reader tell whether a change is an
improvement. `apps/autoraffkat/SHARED-AUDIO.md` carries the full list.
