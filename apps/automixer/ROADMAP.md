# Roadmap: automixer

What is planned, in order, and what has to be true before each step starts.

---

## 1. Prove the Hindenburg path on real episodes (now)

`automixer episode.nhsx` mixes a Hindenburg session: cuts, fades and region
clip gain from the session, levels and mastering from the shared chain.
Per-track plugin parameters (`--track-params`, TUI Plugins tab) let one
speaker get more cleanup than the others.

Before anything is built on top of it:

- A few real episodes, listened to against the hand-made render with
  `scripts/ab/compare.py` (loudness-matched).
- Settle which controls are actually touched per episode. So far: the
  programme target, dxRevive amount per speaker, and dxRevive's model. That
  list is the GUI's first screen; everything else stays one level down or
  is not a control.

First result (pikis 2026-09-11, loudness-matched): automixer with dxRevive
Studio 2 at 25 / 25 / 50 % (Olli / Kari / Panu — Panu's room is the
reverberant one) beat both the hand render and automixer without
dxRevive. Per-speaker cleanup is a real control.

## 2. A desktop GUI like autoraffkat's

**Why:** the TUI works, but choosing files, speakers and per-speaker cleanup
is easier to see than to type, and the result should be listenable in the
same window.

**Shape** — the pattern the repo already has, not a new one:

- A local FastAPI server with a browser UI in a pywebview window
  (autoraffkat's `server/`, podcast-magic's lighter `gui.py`).
- The render runs in a child process that reports progress as
  line-delimited JSON (autoraffkat's `audio/worker.py`): the plug-in must
  load on a main thread, and a crashing plug-in must take nothing with it.
- Screens: pick files or one `.nhsx` → speakers and music (role, per-speaker
  cleanup amount) → target and mastering → render with progress → A/B the
  result against a reference (reuse `scripts/ab/vertailu.html`).

**Rules that come with it** (see the root `CLAUDE.md` and autoraffkat's):

- Every user-visible string in Finnish and English.
- A UI smoke test that renders every view and fires every handler, and that
  fails on an uncalled function — as `apps/autoraffkat/tests/ui_smoke.js`.
- A measured default is not a slider on the first screen.

**Size:** medium, about two to three working sessions. automixer needs a
fraction of autoraffkat's UI: no picture, no cuts, no Final Cut export.

**Starts when** step 1 has settled which controls are real.

## 3. Faster re-render after small changes (planned, owner request 2026-12-14)

**Ask (owner):** "nopeuta re-renderiä hieman muuttuneilla asetuksilla". A mix
redone after a small change should not run dxRevive again on audio it has
already processed.

**Where things stand.** `stem_cache` (podcast#339) caches a whole processed
speech track. That track is processed again in full whenever anything in its
key changes. Two common cases still cost a full plug-in run per track:

1. **A chain setting changes:** high-pass, de-smack, rider, target,
   multiband. Every speech track runs dxRevive again, although its input did
   not change.
2. **A small edit in one track:** a cut, or words deleted through the kuulas
   transcript. That track runs dxRevive again over its whole length, although
   most of its audio is the same as before, only shifted.

**Facts from the code (checked 2026-12-14, `packages/speechmix`):**

- `chain.process` runs the plug-in **first**, on the stem as read. The only
  steps before it are mono and, when de-bleeding is on, `stems.debleed`.
  Cleanup (high-pass, de-smack), measuring, the rider and dynamics
  (normalisation to target, limiter, PSR guard) all come after.
  `STAGES_PLUGIN` weighs the plug-in at 0.95 of a track's time.
- So the plug-in's output depends only on: its input array (after
  mono/de-bleed), the rate, the plug-in (bundle, parameters, state), and how
  the file is split into pieces. No chain setting affects it.
- `apply_plugin` / `_apply_pool` split a file into `min(workers, len / PIECE_MIN)`
  pieces (`PIECE_MIN` = 120 s). Each piece is its own `reset=True` run with
  `PIECE_MARGIN` = 5 s of margin on both sides. Seams are moved to the
  quietest point within `PIECE_SEAM_SEARCH` (`_piece_edges`). The output
  depends on the split (seam residual about −84 dBFS), so the split must be
  part of any key.
- dxRevive depends on level, so the input level is part of the input. kuulas
  bakes the track gain and envelopes into the stem, so a level change is a
  new input.
- `stems.debleed` estimates its filter from the whole programme. With
  de-bleeding on, any change in any microphone changes every track's
  plug-in input. Neither step below helps then. The owner runs
  `--no-debleed`.

### Step A: cache the plug-in's output separately (first PR)

Cures case 1. Small and safe; do it first.

- **speechmix** (`chain.process`): new optional argument
  `plugin_cache=None`, an object with `get(key) -> np.ndarray | None` and
  `put(key, array)`. speechmix knows nothing about folders.
  `chain.plugin_key(audio, rate, plugin_id, layout)` computes the key from:
  - the input array's float32 bytes and shape,
  - the rate,
  - `plugin_id`, supplied by the caller,
  - the piece layout (the worker count, plus `PIECE_MIN`, `PIECE_MARGIN`
    and `PIECE_SEAM_*`),
  - a version constant for the plug-in step.

  On a hit, `apply_plugin` is skipped and `done("plugin")` is still reported.
  On a miss, the output is put into the cache after the length check. The
  lag check (`lag_samples` against `original`) runs in both cases.
- **automixer** (`stem_cache`): a second namespace, `plugin/<key>/`, holding
  the output as a 32-bit float WAV (bit-exact, so a cached run equals a
  fresh one). It goes under the same LRU cap as the track entries, and
  `prune` handles both.
  - `plugin_id` is `plugin_digest(path)` plus the resolved per-track
    parameters plus the state digest. Build it with the same parts as
    `cache_key` in `stems_mix.py`, and factor that code out rather than
    copy it.
  - The whole-track entry stays as the first level: a full hit still skips
    everything.
- **Size:** a 47-minute mono track at 48 kHz in float32 is about 540 MB.
  Leave the 20 GB cap as it is, but log the size of the plug-in namespace in
  the "cache:" line.
- **Tests** (`apps/automixer/tests/test_stem_cache.py`; red first). As the
  plug-in, use a real stateful pedalboard plug-in (for example
  `pedalboard.Compressor`, or a `Delay` with mix 0.5), not a pass-through,
  so a wrong seam or a missing reset shows.
  - Run twice; between the runs change `rider`, `high_pass`,
    `target_lufs`, or `speech_multiband`. Then:
    - `apply_plugin` is not called on the second run (spy on it);
    - `process_stem` is called;
    - the output equals, bit for bit, a run with `cache=False` and the new
      settings.
  - A changed plug-in parameter, a changed plug-in file, or a different
    worker count runs the plug-in again.
  - With de-bleeding on and another microphone changed, the plug-in runs
    again.
- **Done when:** a second mix with only chain settings changed runs no
  plug-in, and gives exactly the result of a fresh mix.

### Step B: segments that survive an edit (second PR)

Cures case 2. Harder. Start it only after A has been merged and the owner
has used it.

**Idea.** Content-defined segments. Split the plug-in input at pauses chosen
by the audio itself, not at positions. A cut then changes only the segment
it falls in; the segments after it have the same audio and the same keys,
only at new positions.

**Measure first** (step B0, a short note in this file before any code):

- Export one edit from kuulas twice: once as it is, once with a 10 s cut in
  the middle of one track.
- Check that the samples after the cut are **bit-identical**, only shifted.
  Things that could break this: dither, fractional clip positions,
  resampling, fades that cross the cut, and a level envelope that is keyed
  to time.
- If they are not identical, find out why and fix it in kuulas first, or
  stop here. Without identical samples, segments never hit.

**Splitting** (`speechmix.chain`, a new `content_edges(audio, rate)`):

- **Candidate seams:** silent runs of at least 400 ms below an **absolute**
  −55 dBFS, measured in 10 ms RMS frames on the mono input. Do not use a
  relative threshold: it is measured over the whole file and would move
  every seam after an edit. The seam is the middle of the run.
- **Which candidates become seams:** decide locally, so the choice
  resynchronises right after an edit. A candidate is a seam when its silent
  run is at least `SEG_PAUSE` (start at 700 ms) and the previous seam is at
  least `SEG_MIN` (30 s) back. If no seam comes for `SEG_MAX` (240 s), cut at
  the quietest point of the last 60 s; that one resynchronises too. Tune the
  three constants on real episodes so that the median segment is 60–120 s.
- Each segment runs as now: its own `reset=True` run with `PIECE_MARGIN` on
  both sides. The workers take segments from a queue; `PluginPool.run`
  already maps over an iterable.
- **Trap:** `PluginPool.plugin(index)` returns `instances[index % len]`.
  pedalboard requires an instance to be used on the thread that loaded it,
  and with more segments than workers that mapping no longer guarantees it.
  Take the running thread's own instance (thread-local) instead. Add a test
  with more segments than workers.
- **Segment key:** the samples of the segment **with its margins**, the
  margins, and `plugin_id`. An edit within 5 s of a seam therefore also
  invalidates the neighbouring segment, as it must.

**Keeping cached and fresh results equal.** With the cache on, always split
by content, the first run included, so a cached run equals a fresh one. The
cost is more margin to process: 2 × 5 s on a 90 s segment is about 11 %
more plug-in time on a first run. Measure it, and consider a shorter margin
only after a listening test. Do not change the old split while the cache is
off.

**Everything after the plug-in** (cleanup, measuring, rider, dynamics) works
on the whole track and runs every time. It is cheap.

**Tests:**

- A synthetic track with speech-like bursts and pauses, and a stateful
  pedalboard plug-in. Cut 10 s in the middle, then run again. Assert:
  - only the segments that touch the cut run again (count the calls);
  - the output equals a fresh `cache=False` run on the cut track, bit for
    bit;
  - the seams after the cut are the old seams shifted by exactly the length
    of the cut.
- `content_edges` is deterministic, and every segment is within
  `SEG_MIN`..`SEG_MAX`, the last one excepted.
- A track with no pauses falls back to the forced seam and still works.
- **Done when:** in the owner's real episode, a 10 s cut in one track runs
  that track's plug-in for less than a quarter of its full time. The owner
  checks this on the Mac with dxRevive; CI cannot.

### Step C: tell the user what was reused (third PR, small)

- automixer prints one line per mix, e.g. `cache: 3/4 tracks reused, 41/46
  plug-in segments reused, 12.3 GB`. With `--events`, it also emits a
  `cache` event with the same numbers.
- kuulas shows the line in the automix toast or log. This is a separate
  kuulas PR after the podcast pin moves.

### Rules for whoever builds this

- Follow the root `CLAUDE.md`: red-green, `uv run ruff check .` clean, commit
  only your own paths, squash PRs.
- Bump the automixer CalVer with `scripts/bump_version.py automixer`, then
  run `uv lock`. If an older uv lowers the `revision` line, put it back.
  Update `CHANGELOG.md`, `README.md` (the cache option) and `PIPELINE.md`
  (the "Cache" section).
- `tests/conftest.py` turns the cache off for the whole test session. Turn
  it on per test only. `scripts/bench_stems_mix.py` keeps the cache off.
- The cache must never stop a mix: any read or write error means that piece
  is processed as if there were no cache.
- After each podcast merge, move the podcast pin in kuulas
  (`.github/workflows/ci.yml` ×4, `dmg.yml` ×3; not the Colab pin) so that
  the dmg gets it.

## 3b. Finished files with chapters: built, not yet used for real

`--deliver` and `--chapters` (see the README). Open:

- Not tried on a real episode, nor in a podcast app. Chapters were read back
  with ffprobe only; Apple Podcasts, Overcast and the like are unverified.
- kuulas's side (the dialog, shifting chapters for a range export) is its own.
- The true peak of the lossy file is not checked. autoraffkat does
  (`render.encode_audio`): AAC can push peaks over the limit the WAV kept.
- `--deliver` writes no title or artist (`speechmix.delivery` can, there is no
  flag), and no cover picture.
- The packaged app's MP3 encoder (LAME 3.101 beta in jellyfin-ffmpeg 8.1.3) needs 3 s of processor
  time per minute of stereo, against 1 s for LAME 3.99 and 3.100 (M1 Max, 2026-12-25).
- M4A is always written with ffmpeg's own `aac`. kuulas used macOS's encoder (`aac_at`) when ffmpeg
  had it, and asks for the choice in `speechmix.delivery._encode`. The difference is not measured;
  measure first (level, true peak, a listening test at 96 and 128 kbit/s).
- The MP3 is 0.44 dB quieter than the WAV: LAME scales constant-bit-rate input
  by 0.95 (measured with ffmpeg 9.1, LAME 4.1). VBR is not scaled.

## 4. Later

- Export the music files without fades burned in, so automixer's bed
  behaviour (`automixer-beds`, `nhsx.musicbed`) can be matched against the
  by-ear fades on identical material.
- **Done (2026.12.28.3), finished tracks at the speech level** (owner's rule, 2026-12-28): one gain
  per track, clip differences kept. A kuulas export of
  made-up audio went through with its clip differences kept (kuulas's session, 2026-12-28).
  **Not checked:** by ear, or with a real session.
- **Earshot in place of dxRevive** — the long-term goal for the plug-in slot. Level and
  dynamics stay in the chain. Since 2026-12-25 it can be chosen in autoraffkat and
  automixer (`speechmix.earshot`), off by default. Run for real on synthetic speech only
  (hiss, telephone band, echo). Calls come back in time since Earshot 26.12.26.1: 6 samples at
  48 kHz off, 110 early before (median of three synthetic voices, three bands). Short replies on calls are kept
  since 26.12.27.1, and noises left out again since 26.12.27.2, the version now asked for (by Earshot's
  measurement and the owner's ear there; not run here). Open:
  - Nobody has listened to a whole restored episode. Until the owner has, dxRevive stays.
  - Its speed varies, and why is not known. On one Mac (M1 Max), synthetic phone speech took 0.6
    times its length on 2026-12-25 and 2.5 to 4.4 times on 2026-12-26, with Earshot 26.12.25.1 and
    26.12.26.1 alike. At four times, an hour-long call
    started after 20:00 is stopped at midnight.
  - A restored call beside another microphone that hears the same voice has not been tested.
    Sidon's result cannot be mixed with its own input (half and half loses 2.5 dB, by
    Earshot's measurement); the chain never does that, it takes the result whole.
  - **Done (2026.12.28.2), once for all voices:** `--speech-plugins-on-bus`, off by default. **Not
    checked:** with Earshot itself, or by ear against a run per track. It hears the speech after
    our compression, which Earshot was not measured on.
  - **Done (2026.12.28.3), tagged tracks share a run:** `--track-plugin TRACK=PLUGIN[#RUN]`, the
    owner's idea (2026-12-28): tracks with the same tag are a bus, summed before the levelling.
    For kuulas folders and Hindenburg sessions. **Not checked:** with Earshot itself, by ear, or
    how one leveller treats several people. **Open:** the terminal interface and plain files.
  - **Built, waits for an Earshot release:** Earshot is told when the owner of each microphone
    speaks (`restore --speech`), from the same mask as the level rider, and restores only that.
    It says itself whether it takes the times, so nothing changes until `VERSION` and `COMMIT`
    name one that does. Not told: the shared runs (`--track-plugin`, `--speech-plugins-on-bus`).
    **Not checked:** by ear, or on a whole episode.
  - **Built 2026-12-29:** de-bleed leaves digital silence (kuulas's Auto-Silence) as it is and
    does not learn from it. It used to put the other speaker there, inverted: with the
    microphone closed for half of their speech, 6 dB under the bleed, in made-up noise, where
    the open parts also kept half of their bleed (3 dB off, now 42). A microphone open for
    under 20 s of the other's solo speech now gets no de-bleed. **Not checked:** a real export.
  - A run is refused at night but not planned around it: a mix started at 23:30 with an hour
    of tracks is stopped at midnight.
  - Both apps process again after Earshot is updated: automixer's cache and autoraffkat's
    stamp have its version and commit.
  - Not checked: Earshot started from the signed, packaged apps; kuulas.
- Music beds exported from Ableton without fades, so the plateau and the
  fade shape can be matched to the user's own instead of baked-in ones.
- Ducked-time EQ and pan beyond the mid carve (`speechmix.stems`,
  `CARVE_DB` = 3 dB at 1–4 kHz, sides, bass and kick untouched): the 3 dB
  is a default, not measured. Tune it by ear on the blind-test page.
