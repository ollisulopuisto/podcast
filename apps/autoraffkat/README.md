# autoraffkat

Automatic multicam editing for interview and podcast video on macOS. Export an
FCPXML from Final Cut Pro and get a new FCPXML back, where the picture cuts to
whoever is talking. The cut is decided from the microphone tracks. The normal
workflow writes an editable Final Cut timeline; **Render video** also renders
an MP4 of that edit without opening Final Cut Pro.

Final Cut is optional for everything before the cut, too: **Import media**
syncs separate microphone recordings to the cameras by their audio and writes
the source project itself, and the programme's in and out points are set
straight on the preview timeline. Cameras and microphones often sit in
different folders: pressing **Import media** again adds the new picks to the
open selection instead of replacing it, and the panel's **Close** starts
over. The package panel's intro, outro, credits and music beds are picked with
the system file dialog. **Generated text** cards are rendered by Tekstitys
(`render-alpha`): autoraffkat finds it on `PATH`, in
`/Applications/Tekstitys.app` or `~/Applications`, or at the path in
`AUTORAFFKAT_TEKSTITYS`, and the panel says so when it is missing. The variable names a program that autoraffkat runs, so set it only to a Tekstitys CLI you trust. The sync panel draws a timeline of
how each audio file lines up with the chosen camera, so the estimated offsets and any file that needs a second
look are visible before you import.

*[Suomenkielinen README](README.fi.md) · [Design notes](DESIGN.md) · [Roadmap](ROADMAP.md)*

![Earlier interface screenshot showing the previous track setup layout, with the preview bar and cut list below.](screenshot.png)

*The screenshot shows an earlier setup layout. The current track list assigns
people to video tracks; the preview bar shows the whole episode at a glance,
and the list under it is every cut the export will make. Pictured: editing episode 53 of
[Peter & Peter](https://www.youtube.com/@peterpeterhistoria), a Finnish show
about history.*

![The resulting multicam timeline in Final Cut Pro with cuts switched between camera angles and dialogue tracks attached below.](screenshot-fcpx.png)

*The imported result in Final Cut Pro: an ordinary multicam timeline with all
angles, cuts and dialogue roles in place.*

* **The angles switch on the audio**, not on a rhythm: each speaker's
  microphone decides when their camera is on screen.
* **Long turns and overlapping speech are rules you set once** — cut to the
  wide, hold the current shot, or let the louder microphone win.
* **Milliseconds per adjustment.** Moving a slider re-decides the whole
  episode and redraws the preview without writing a file.
* **Final Cut Pro all the way out.** A multicam source produces a multicam
  timeline; angles, roles and sync survive the round trip.


## Trailer layouts

Trailer mode keeps a single trailer as an editable 1080×1920 Final Cut timeline.
Choose **Wide + your video** for a 1080×608 strip above or below the space for
your own video (1080×1312), or **50 / 50** for the existing 1080×960 halves.
New visits start wide; the layout choice is remembered in this browser.
The full-height trailer remains underneath both optional, video-only panel
lanes. **Full frame only** disables both panel lanes. Add your own video,
subtitles and audio adjustments in Final Cut; this mode does not import or
sync commentary or burn subtitles into an MP4.

Changing the layout does not discard the cuts or manual framing. Up/Down
select a piece, Left/Right adjust the full-frame crop, Option+Left/Right
adjust the panel crop, and M merges with the previous piece. The same layout
is used in the preview and FCPXML export. API callers that omit `layout`
still get the legacy halves; use `layout: "wide"` for the new strip.


## Usage

```
uv run autoraffkat
```

With no argument the source is found in the working directory: a single export
opens straight away, several give you a numbered choice (Enter picks the
newest), and an empty directory opens a Finder dialog. You can still pass a
path, and a `.fcpxmld` bundle works as-is:

```
uv run autoraffkat "episode 12.fcpxmld"
uv run autoraffkat --pick            # go straight to the file dialog
```

For a single long video with manually chosen moments, render each range as a
separate vertical clip from the command line:

```csv
name,start,end
intro,00:03:20.000,00:03:48.200
best-story,00:17:05.500,00:17:42.000
```

```bash
uv run autoraffkat render-clips interview.mp4 \
  --cuts moments.csv --output-dir shorts/
```

The command writes a temporary one-video FCPXML project for each range, then
uses autoraffkat's existing 9:16 renderer. Face tracking frames each clip on
the detected face; if face tracking is unavailable, the clip uses a centered
crop. `--center-crop` skips face measurement, and `--overwrite` permits replacing
existing output files. `start` and `end` are source-video times in
`HH:MM:SS.mmm`, `MM:SS.mmm`, or seconds. The optional `name` column supplies
the output filename; otherwise clips are named `clip-001`, `clip-002`, and so
on. The command prints an `OUTPUT` line for each rendered file so another CLI
can pass the results directly to PyCapSlap.

Existing `-cut` exports are never offered as a source: the loop always
returns to the original.

The browser opens at `http://127.0.0.1:8731/`.

The loop:

1. Sync picture and sound in Final Cut, export the XML.
2. Open the XML here, name the tracks, move the sliders.
3. Export the XML (`⌘E`, `Ctrl+E` on Windows), import into Final Cut, watch.
4. If it isn't right, back to step 2.

Every keyboard shortcut is listed in the app: press `?` or the **Shortcuts**
button in the header.

Steps 2 and 3 are milliseconds apart: moving a slider runs only the decision
layer, and the preview bar shows the result without a round trip through XML.

Export writes a new file `episode-cut broadcast.fcpxml`; the source XML is
never touched. Settings are saved next to it as `episode.autoraffkat.json`.

The name says what was cut: the rhythm preset always, plus any control that
deviates from the default (`episode-cut custom 3s louder stay audio.fcpxml`).
In Final Cut's browser the name is all that separates one rough cut from the
next, and `-cut` and `-cut v2` do not say which one was the fast one. Turn it
off with **Settings in the file name** in the Project section; the path shown
in the interface follows the controls, so the effect is visible before you
export.

An earlier export is never overwritten either. If `episode-cut broadcast.fcpxml`
exists, the next one becomes `episode-cut broadcast v2.fcpxml`, then `v3`, and
so on. The number runs within one set of settings: a cut made with different
controls is a different file, not the next version of the same one.

Every control also travels inside the exported XML. The sequence carries a
one-line `<note>` — the version, the rhythm, the shot lengths, the rules,
whether the microphones were processed — and a `<metadata>` block with one
`<md>` entry per setting plus the complete settings JSON under
`fi.autoraffkat.settings`. That block is what makes a cut reproducible from
the file alone, on a machine that never saw the settings file.

When the source is a `.fcpxmld` bundle, neither file goes inside it. Both land
beside it and take the bundle's name: `episode 12.fcpxmld` produces
`episode 12-cut broadcast.fcpxml` and `episode 12.autoraffkat.json`. The
bundle belongs to Final Cut.

A new episode inherits its roles from the previous one, and a track that has
no saved role yet — even in an episode that has settings — gets the same
guess as a first open: a sound file is a microphone named after the first
word of its file name. Track keys are derived
from filenames, so `CAM 1` is the same camera next week too. Inheritance
looks in the XML's directory, the one above it, and any `.fcpxmld` bundles
there; the source is shown under the title as "Roles inherited from". An
episode's own settings always win.

### Download

[Releases](../../releases) carries a disk image for Apple Silicon, built and
published by CI from an `autoraffkat-v*` tag. The app and disk image are
Developer ID signed; the disk image is notarised and has Apple's ticket
stapled to it.

Everything in the package is arm64, ffmpeg included, so there is no Rosetta
step. Intel Macs need a package of their own: GitHub no longer offers free
Intel runners, so build it on an Intel machine with `scripts/build_app.py
--dmg`, which fetches the matching Intel binaries by itself.

From 2026.12.18.4 the app updates itself with [Sparkle](https://sparkle-project.org):
it checks once a day, and **autoraffkat → Check for Updates…** checks now. The feed is
`appcast.xml` on the `autoraffkat-updates` pre-release, rewritten by every
`autoraffkat-v*` release. Each disk image is signed with an EdDSA key, the
`SPARKLE_ED_PRIVATE_KEY` secret (a key pair of its own, not kuulas's); the build
derives the public half from it for `Info.plist`, so nothing is committed and the two
cannot drift apart. A tag release fails without the secret. Versions before 2026.12.18.4 have no updater:
install one release by hand. Hand-built Intel packages are not offered the arm64
updates.

### Install from source

```
brew install ffmpeg
uv sync            # or: pip install -e .
```

Requires Python 3.11+, ffmpeg, and macOS for the file dialog and thumbnails.
Everything else is cross-platform.

### Desktop app

Long-running project analysis, audio processing, video measurements and video
rendering temporarily suppress macOS App Nap. The activity ends with the job,
and the Mac is still allowed to enter system idle sleep. The audio worker
holds its own activity because it runs as a separate process.

```
uv run python scripts/build_app.py          # dist/autoraffkat.app
uv run python scripts/build_app.py --dmg    # …and dist/autoraffkat.dmg
```

Pushing an `autoraffkat-v*` tag runs the same two commands on CI and publishes the disk
image to Releases; see `.github/workflows/build-autoraffkat.yml`.

The build bundles static ffmpeg and ffprobe binaries, downloading them into
`bin/` from [jellyfin-ffmpeg](https://github.com/jellyfin/jellyfin-ffmpeg) (GPL
version 3) at a pinned version with SHA-256 checks (`scripts/fetch_ffmpeg.py` at
the repository root). It fetches the architecture it is running on, and replaces
a binary of the wrong one or an old version — a mismatch works on the build
machine and fails on the user's. `scripts/make_dmg.py` packs an already-built app on
its own; it copies with `ditto` rather than a plain file copy, because the
signature covers extended attributes and symlinks and a plain copy breaks it
in a way that only shows up on somebody else's machine.

## Input

Three kinds of source are supported:

* **synchronised clip** (`sync-clip`), cameras and microphones on lanes
* **project timeline** (`project` > `sequence` > `spine`), laid out by hand
* **multicam clip** (`mc-clip`), cameras and microphones as angles

Sync is read from the XML, never recalculated. The frame rate is probed from
the first video file that exists on disk; the sequence or asset format is
consulted only when the media cannot be read, and 25 fps is the last resort.
A format resource that disagrees with the media loses — a 60 fps recording
exported from a 25 fps project stays 60 fps.

Only a **multicam clip** source lets autoraffkat write a multicam clip
back — pick a camera angle later in Final Cut without re-exporting. A
**synchronised clip** or a hand-laid **project timeline** still cuts
correctly, but the export is flat: one track, one asset per shot, no angle
to switch afterwards. If that happens on export, the panel says so and
names the fix; see below.

### Building the multicam clip, from cameras and mics

For three cameras and two separate microphones, in Final Cut Pro:

1. Import all five files into an event.
2. Select all five in the browser.
3. Right-click → **New Multicam Clip…** (or *File* → *New* → *Multicam
   Clip…). **Not** *Clip* → *Synchronize Clips…* — that command only
   builds a compound clip with the extra sources on attached lanes, which
   looks similar in the browser but carries no `mc-clip`/angle data at
   all, so autoraffkat (and Final Cut's own angle switching) has nothing
   to work with.
4. In the dialog, set **Synchronization** to *Audio* (or *Timecode* if
   every device was jam-synced) so the two mic tracks line up with the
   cameras' embedded audio, and confirm.
5. Final Cut analyzes and builds the multicam clip in the browser, one
   angle per camera and per mic. Open it (double-click, or the angle
   viewer) to check the sync and rename angles to match speakers if you
   want that to show up later.
6. Drag the multicam clip onto a new sequence — that sequence, exported
   as FCPXML, is what autoraffkat reads. A `sync-clip`/attached-lane
   sequence never becomes a multicam later; the clip has to be built as
   one from the start.

### Multicam and parts

A long recording is usually several multicam clips on the spine — part A,
part B — and in each part the same camera is a separate file. Three cameras in
two parts is six files but three **tracks**: roles, controls and the edit all
work per track, and a track is assembled by angle name.

The track key is derived from the common part of the filenames
(`CAM 1 01` + `CAM 1 02` → `CAM 1`), because angle names
and `angleID`s change from one export to the next while the files do not.
Saved roles therefore survive a re-export.

Parts do not have to match. A guest who leaves after the first part, a mic
added for the middle one: each part may have its own set of cameras and
microphones, and the edit runs over the whole timeline — a microphone
missing from a part only means that speaker is silent there. The same
multicam clip can also appear on the spine more than once, with a section
cut out between.

**Synced angles.** The usual Final Cut workflow syncs each camera with its
microphone first (*Synchronize Clips*) and builds the multicam from those
pairs, so every angle holds a camera *and* a microphone — sometimes several
microphones, when a camera was synced to a multitrack recorder. autoraffkat
splits such an angle into its camera and its microphones, so each can take its
own role. A microphone is followed across parts by its file name with the part
counter dropped — `Tomi_001`/`Tomi_002`, `Tomi 1`/`Tomi 2`, `Vieras-A`/`-B`
and `ZOOM0001_Tr2`/`ZOOM0002_Tr2` are one track each — so it does not matter
that angle 2 carries the guest's microphone in one part and someone else's in
the next. When two files of one part fit the same pattern it is not guessed;
you get one card more. In the export the camera on screen plays its own
microphones from its angle, every microphone plays exactly once, and the
cameras' own sound stays off.

### Remote Host Execution

You can run autoraffkat entirely on a faster remote host (e.g. a dedicated Mac or workstation) to offload envelope calculation and heavy VST audio processing:

```
uv run autoraffkat --host 0.0.0.0 --port 8731 --no-gui --no-browser "episode 12.fcpxmld"
```

Open `http://<remote-ip>:8731/` in your local browser. Media files referenced by the XML must be accessible on the remote host (e.g. on a mounted 10GbE network share or synced folder).

### Plug-in Locations

External VST3 and AU plug-ins are discovered automatically from standard locations:
* **macOS:** `/Library/Audio/Plug-Ins/VST3`, `~/Library/Audio/Plug-Ins/VST3`, `/Library/Audio/Plug-Ins/Components`, `~/Library/Audio/Plug-Ins/Components`
* **Linux:** `/usr/lib/vst3`, `/usr/local/lib/vst3`, `~/.vst3`, `~/.local/lib/vst3`
* **Windows:** `%CommonProgramFiles%\VST3`, `%LOCALAPPDATA%\Programs\Common\VST3`

Once a plug-in is selected, its own controls appear below the field — the same
parameters the plug-in exposes to a host, in the plug-in's own units (dB, %,
on/off). Only the controls you touch are saved; the rest stay at the plug-in's
own defaults. **Plug-in defaults** clears them all. The settings belong to the
plug-in they were read from: choosing another plug-in clears them, because the
same name in another plug-in would land on the wrong control.

### Earshot

[Earshot](https://github.com/ollisulopuisto/earshot) is an open restorer that can stand in
for a plug-in such as dxRevive. Press **Install Earshot** under *Sound → More settings → Restoration
plug-in* (Apple silicon Macs; it needs [uv](https://docs.astral.sh/uv)), or run the same line in Terminal. The
button says **Update Earshot** when yours is older than the app accepts, or works but a newer one is
recommended; after an update, tracks are processed again. An install can be cancelled. Earshot never
updates by itself:

```bash
uv tool install --python 3.13 "earshot[dpdfnet,wpe,unipase] @ git+https://github.com/ollisulopuisto/earshot@acaea7f9544342161a16e754747b7bb6e5688670"
```

It listens to each microphone and settles on what to repair, so there is nothing to
adjust. Allow one to four times the track's length; the first run also fetches over a gigabyte of
models. It does not run between 00:00 and 07:00 Helsinki time: processing started then
goes on without it and says so, and a microphone still being restored at midnight is
left as it was.

## Controls

**Rhythm & Profile**: Choose a macro pacing profile or tune individually:
* **Broadcast & Podcast** (default): 2.5s minimum shot, 300ms J-cut lead, 600ms L-cut hang, 14s monologue break. Balanced, natural rhythm.
* **Mellow**: 4.5s minimum shot, 150ms lead, 1000ms hang, 22s monologue break. Leisurely documentary pacing.
* **Hectic**: 1.4s minimum shot, 400ms lead, 250ms hang, 8s monologue break. Snappy, fast-paced debate and comedy.
* **Custom**: Individually adjusted parameters.

**Per track** (microphones): sensitivity, i.e. how many decibels above the
noise floor counts as speech, and a gain trim. Sensitivity is a threshold
*relative to the floor*, so gain does not move it; gain only affects how
microphones compare against each other during overlapping speech.

**A speaker without a microphone**: give their close-up a speaker name and
no microphone, and autoraffkat reads speech from their lips instead. It
decodes the close-up at 10 frames a second, measures how much the mouth
moves, and feeds the result through the same decision as a microphone
(sensitivity still applies, 9 dB over the floor by default). It is slow, minutes
per camera and hour, so it starts by itself only when a speaker has no
microphone, runs in the background and is kept on disk; the edit waits until
it is done. Measured on two episodes with microphones as the truth: lip
movement told speaking from silence at AUC 0.82–0.91 for a close-up, and with a
mixdown saying *when* someone talks, comparing two close-ups picked *who* 93 %
of the time. The wide shot is no use for this (faces too small). The cut settings have a row for it (**Speech from the picture**), with a switch, the progress, and a retry button.

If you cut the multicam clip yourself in Final Cut before exporting (several `<mc-clip>` parts with the source jumping between them), each such seam stays a cut and the camera changes across it. With no microphone roles, the source's own audio track stays switched on in the export.

**Global & Split Edits**:
* **Shortest shot**: minimum duration a camera stays on screen.
* **Lead (J-cut)**: cuts to the incoming speaker before their voice crosses the threshold, capturing pre-speech inhales and reactions.
* **Hang (L-cut)**: holds the outgoing speaker on screen after speech ceases, giving conversational pauses space to breathe.
* **Confirm time**: speech must continue this long before triggering a cut.
* **1/f Dynamic Tempo Modulation**: the decision engine tracks conversation density over rolling 45s windows, naturally compressing dwell times during fast banter and expanding them during slower storytelling.

**Long turn**: one close-up doesn't carry forever. Once the same speaker has
held the floor for the set time (default 14 s), the picture cuts at the nearest natural breath or pause. Three ways to continue:

* **Return to speaker** — the wide lasts "wide duration", then back to the
  same shot. A monologue breathes, the rhythm stays with the speaker.
* **Stay wide** — the wide continues until somebody else speaks. Fewer cuts,
  and a long monologue reads as a situation rather than a face.
* **Reaction shot** — cuts to a silent co-host's close-up for "wide duration", then returns to the active speaker. (Falls back to wide if no second close-up exists).

Zero disables the rule. The wide never falls below the shortest shot, even if
"wide duration" is set lower.

**No wide (remote recordings)**: when every camera shows one person, the
wide's place is taken by everyone side by side: the opening and closing shots,
long-turn breaks and crosstalk. Two people talking over each other or going
back and forth quickly are shown as a pair. Columns in 16:9, rows in a
vertical export, 2×2 for four people; with more than four the cut stays on
close-ups. Of three people, the one on screen the most sits in the middle, so
cuts to and from their close-up do not move the eye.

**Background picture**: Package → Background when people are side by side takes
your own picture (episode name, logo) and shows the people on it as smaller
panels. The 16:9 export and the vertical one each have their own. The top 17 %
is left for the title (184 px of 1080, 326 px of 1920) unless switched off.
PNG, JPEG or TIFF, with no transparent areas.

**Video files only, no separate audio**: each close-up's own sound is its
speaker's mic. Who is talking, the sound processing and the export then work
as with separate mics. This happens automatically when there is no wide (a
remote recording). With a wide, everyone is in one room and every camera
hears everyone, so the wide's sound is used as one programme track instead.
Sound → Camera audio switches between the two. Pick the videos in Import
media, name each one's speaker and continue: files from a recording platform
(Zencastr, Riverside) already start at the same point, so no sync estimate is
needed. Separate audio files always
win: link them to the videos first (Import media) and they are the mics.

**Overlapping speech**, three rules:

* *Wide* — both talking, cut to the tightest shot that shows everyone
  talking: a group shot if one covers them, otherwise the wide
* *Hold current* — don't cut at all
* *Louder wins* — the louder one gets the shot once the gap exceeds
  `dominance`

All three respect a minimum overlap duration: a fleeting "mm-hm" doesn't
trigger the rule.

**Micro-movement** (off by default) comes in two styles. **Shorts** is
short-form editing: close-ups punch in when the speaker changes — each time the
picture returns to a speaker — alternating a base framing —
off to the side, with room where the speaker looks — and a centred 112 %
punch-in, so the cut changes both size and composition; a continuing
speaker gets a push-in. **Calm**, described next, is camera variation.

In the calm style, for vertical exports, the plan writes
each spine clip a subtle, deterministic scale treatment — 100–110 % total,
short cuts static, longer clips a slow push/pull — so a 9:16 Smart Conform
cut feels like camera variation instead of a static centre crop. Position
is never touched (Smart Conform's framing stays authoritative), wide shots
stay still, and adjacent clips never jump far enough to read as a new edit.
Same settings, same plan: a re-export reproduces the file. The export name
carries `move` so the two versions of the same cut stay apart in the
browser, and every clip carries a keyword — the speaker's name, or «Laaja»
for the wide — which is how a batch of clips is selected in Final Cut's
timeline index.

**Render video** (next to Export): writes the export as usual and renders
an MP4 beside it — the same cuts, framing, micro-movement, reaction shots
and mixed audio as Final Cut would show from that XML, without opening
Final Cut. Meant for the whole-episode vertical video that a clip-picking
app scans for shorts; when you adjust the edit by hand, export from Final
Cut instead. Renders run at several times real time.

**Vertical export** (off by default): the project is written as 1080×1920,
every picture is set to Spatial Conform **Fill**, and each close-up gets a
*measured* transform on top — so importing into Final Cut is the final step;
no Smart Conform round-trip. The speaker's face lands on the centreline, and
the close-ups are evened out: the camera with the biggest face stays at
100 %, the others zoom in until the faces match (at most 110 %), and a
zoomed face is moved to the same height as the unzoomed one — so shot and
reverse shot mirror each other when the cut goes back and forth. The
framing comes from the same measurement the reaction shots use (turn on
**Measure video** once; the toggle starts it for you).

With *One picture* the vertical export has no wide at all: a wide cropped
to 9:16 is a third of the room, so overlapping speech, long-take breaks and
the opening and closing wide keep the previous close-up instead, and
reaction squares are never the wide. In the layouts the wide is shown whole
and these rules apply as usual.

Wides and group shots follow the speaker: in the vertical export they are
split where the speaker changes, and each piece is framed on that person's
face. Which face is whom is measured from the mouths — the one that opens
when a microphone talks — separately for each part, so a camera that shows
two people in one part and one in the next is fine. The camera card shows
the result left to right; if it is wrong, click a name to move it left and
that order is used instead. The framing is steady: small movement in the
chair never reframes, and the frame only moves when someone stays
somewhere else for half a minute or more — the camera was moved, or they
stood up and sat down differently. Unmeasured clips stay centred in the fill rather
than guessed, and the export warns about unmeasured close-ups. Composes with micro-movement, which multiplies
on top of the reframe.

**Layout** (vertical export only): *One picture* is the default, the picture
cuts to whoever is talking. *Wide on top* and *Wide at the bottom* show two
pictures at once: the wide across the full width in a 16:9 panel of its own
(1080×608, so nothing is cropped from it), and the speaker's close-up filling
the rest of the screen (1080×1312), framed on the face like any vertical
close-up. The wide stays on screen the whole time and the lower picture cuts
as usual; where the cut chooses the wide itself, the lower panel shows it
framed on whoever is talking. Reaction shots replace only the close-up panel.
Micro-movement is off in these layouts, because a zoom would change the
panel's aspect ratio. Written for multicam sources; the export name carries
`widetop` or `widebottom`.

*Automatic* mixes them over the episode. A shot held for 12 s or more is one
person's turn and stays a single picture filling the screen; shorter shots are
a quick exchange and get the wide on top. A stretch has to last at least 20 s
to keep its layout (a short stretch joins its longer neighbour), so the
structure never flickers. Reaction shots follow the layout of the shot they
sit on: over a held shot they are the second square of a stacked pair, in the
middle of an exchange they replace the lower panel. Both numbers are taste,
not measurement, and live in `autolayout.py`. The name carries `autolayout`.

## Tuning

| Symptom | Fix |
|---|---|
| Shots change too often | Raise **shortest shot**. If that isn't enough, raise **confirm time**: short noises stop counting as speech. |
| The cut arrives late | Raise **lead**. Half a second is usually too much; 0.1–0.3 s is enough. |
| Wrong camera during quiet moments | The microphone is hearing the other speaker as bleed. Raise that microphone's **sensitivity**. |
| One speaker always wins overlaps | The microphones sit at different levels. Raise the quieter one's **gain**. It only affects the comparison between microphones, not the threshold. |
| Cuts to the wide too eagerly | Raise **shortest overlap** so backchannelling doesn't trigger the rule. |

## Layout

```
src/autoraffkat/
  timeline.py        rational time from FCPXML (Fraction): the fcpxml package's
  model.py           media, roles, settings, segments
  finalcut/read.py   the reader (package fcpxml) plus ffprobe, relink, texts
  finalcut/write.py  new project out, flat or multicam
  audio/envelope.py  ffmpeg + RMS, disk cache                SLOW
  audio/chain.py     channel strip: pedalboard + plug-ins
  audio/mix.py       which files, where, and the sync guard  SLOW
  analysis.py        envelopes onto the timeline grid
  decide.py          thresholds, durations, overlap rules    FAST
  movement.py        vertical micro-movement plan            FAST
  reframe.py         vertical reframe from face measurement  FAST
  preview.py         bar summarised for the browser
  project.py         settings as JSON beside the XML
  i18n.py            server messages in two languages
  probe.py           file facts via ffprobe
  thumbs.py          a frame from the middle of a camera file
  pick.py            finding and choosing the source at startup
  server/app.py      HTTP interface
  server/static/     the interface (i18n.js = browser strings)
```

Full rationale: [`DESIGN.md`](DESIGN.md).

In short, analysis is split in two layers. The envelope (ffmpeg, seconds per
minute of audio) runs once per file and is cached in
`~/Library/Caches/autoraffkat/`. The decision (numpy, 11–38 ms on two hours of
material) runs again on every adjustment. Without that split the interface
would be unusable.

The interface is Python and a local web page rather than SwiftUI: the analysis
code is already Python, and adding video playback later needs no change to the
decision layer.

## HTTP interface

The interface uses these; they work for scripting too.

| | |
|---|---|
| `GET /api/state` | media, roles, controls, envelope progress |
| `POST /api/settings` | controls in, cut list and preview out |
| `POST /api/export` | writes the cut XML, returns the path |
| `POST /api/reload` | re-reads the source XML from disk |
| `POST /api/open` | switches to another XML by path |
| `POST /api/pick` | opens the Finder dialog and returns the chosen path |
| `POST /api/mix` | starts audio processing in the background |
| `GET /api/thumb?track=` | a frame from that track's camera file |
| `GET /api/defaults` | factory settings, for the reset buttons |
| `POST /api/language` | switches the interface language |

```
curl -s -X POST localhost:8731/api/export \
     -H 'Content-Type: application/json' -d @settings.json
```

`POST /api/settings` returns `ok: false` and a readable `problems` list while
the roles are incomplete. That's a normal intermediate state, not an error.

## Language

The interface is available in English and Finnish; the switch is on the title
bar. The default comes from the system (`AUTORAFFKAT_LANG`, `LANG`), and the
choice is saved with the settings and inherited from episode to episode.

Server messages are translated too: an English interface never shows a Finnish
error. Browser strings live in `server/static/i18n.js`, server strings in
`i18n.py`.

Code, comments and docstrings are in Finnish. They are for the maintainers,
not for users.

## Track list

For each video track, check every person who appears in that shot. The same
person can be checked on several tracks, and one track can show several people.
The editor uses those assignments to choose a shot that covers the people
speaking. You can also mark a track as the preferred context shot for openings,
returns and other establishing moments.

Microphones are listed separately. Enter the speaker's name on each microphone;
the video cards use those names in their visibility checkboxes. To add someone
who has no microphone, enter their name on a video card and add them to that
shot. Their visible speech can be measured from a single-person shot. Renaming
the last microphone for a speaker updates their video assignments too.

Each track card shows a frame from the middle of its media. In a multicam the
angle names may only be `1`, `2` and `3`, so seeing the picture makes it easier
to assign the people correctly. The frame is extracted on request and cached.

Audio cards still carry microphone sensitivity and gain. Select the room-tone
track in the audio controls below.

## Controls and defaults

Every value is adjustable and every one has a default that works without
adjustment. The defaults were chosen by measuring real material rather than by
guessing — the reasoning is in [`DESIGN.md`](DESIGN.md).

The only hard-coded values are the channel strip's internal dynamics: the
compressor ratios and times, and the peak ceiling. Their thresholds are
adjustable, and the threshold is the part that changes with the material.

"Reset to defaults" in either group restores the factory values. It exists
because settings are inherited by the next episode: without a way back, one
bad value would travel forever. Roles, speakers and the project name are kept
— those are work, not tuning.

## Output

One cut track on the spine. The cameras' own audio is disabled
(`srcEnable="video"`), microphones are attached as continuous connected clips
on lanes −1, −2, … with their own `dialogue.<speaker>` roles. Cut points are
quantised to frames so the timeline has no gaps and no overlaps. All time is
carried as `Fraction`, because floating-point rounding error accumulates over
thousands of frames.

From a multicam source the output is a multicam edit: one `<mc-clip>` per
shot, so the angle can still be changed by hand in Final Cut afterwards.

## Audio

An unprocessed microphone is typically −40 LUFS, which isn't worth exporting
as-is. "Process audio" runs the microphones through a channel strip:

1. **External plug-in** (VST3 or AU) first — this is where noise reduction and
   restoration happen
2. **High-pass** removes rumble
3. **Click removal** cleans up lip smacks
4. **Normalisation** to the target loudness, measured on the cleaned signal
5. **Compression** in two stages, fast and slow
6. **Level correction and peak ceiling**

Normalisation is deliberately fourth: compressor thresholds are absolute
decibels, and a −12 dB threshold is never crossed on a −40 LUFS track. The
level is measured again after compression, because LUFS gates quiet passages
relative to the whole and compression moves the reading.

**There is no noise reduction in the chain.** The high-pass removes rumble and
the de-clicker removes lip smacks, but broadband noise is untouched. That's the
plug-in's job — a good speech restoration tool (dxRevive, for example) does it
better than anything worth writing here.

Note that normalisation raises the noise floor too. A typical lift is
+20…+26 dB, and the interface shows the figure actually applied.

Two rules keep picture and sound together:

* **The original is never touched.** Processed audio is written beside it as
  `mic [mix].wav`, and the export points at that.
* **The sample count never changes and the audio never shifts.** Length is
  checked twice and any shift is measured by cross-correlation — a plug-in can
  report its latency incorrectly and return a correct-length but misplaced
  track. Anything that deviates is discarded.

Analysis always runs on the raw audio, because compression raises the noise
floor and flattens the difference between microphones — precisely the two
things sensitivity and the overlap rule depend on.

**Room tone**: one camera track can be extracted as its own audio track and
attached with the role `effects.Tilaääni` at a set level below speech. It is a
connected clip rather than an angle, so it continues across cuts. It is never
compressed: compressed room tone pumps.

### Optional silence pass

Enable **Silence pass** to fade all dialogue microphone roles during interior
gaps where no speaker is active. The timeline preview adds an amber lane for
each qualifying gap; lighter edges show the fade shoulders. Adjust the
minimum gap, attenuation, and fade length while watching that lane. The
default is off, a 2-second minimum, −60 dB, and a 0.4-second fade. The pass
writes volume automation in FCPXML; it does not process audio files. Room-tone,
music, and camera-audio roles are left alone, and programme head/tail fades
remain controlled by the existing programme fade settings.

### Ducking the other microphone

Optional. While one person talks, the other's microphone is attenuated —
9 dB by default, not muted.

The default is deliberately shallow. The bleed measures about 13 dB below the
speech, so a deeper duck changes the sum by less than 0.1 dB: −9 dB and −15 dB
differ by an average of 34 dB below the mix. The benefit comes from the timing,
not the depth, and a shallow duck does less damage when detection is wrong. Go
deeper only if the microphones are close together or the room is lively.

The control comes from **the same speech detection that drives the picture** —
what you see in the preview bar, already tuned with the sensitivity sliders.
That is the whole idea: the hard part of a gate is the detection, and it is
already done and already on screen.

A threshold alone is not enough. Two microphones in one room hear both
speakers, so both cross the threshold nearly always — measured at 41 % of the
time simultaneously. The bleed is clearly quieter though, so only the
**loudest** microphone stays open, plus any within the "gap to the loudest"
setting. At six decibels both stay open only 6 % of the time, and that is real
overlapping speech.

**Ducking only ever happens underneath the other person's speech.** If nobody
is talking, every microphone stays open. A gate closing into silence is always
audible because nothing masks it; under the onset of another voice it
disappears. The fade down is therefore timed to the other person's speech
starting, **without lookahead**, and the fade back up completes before the
masking voice stops. The fades are slow — 0.25 s down, 0.4 s up — precisely
because they are hidden and don't need to be fast.

The time controls are what make the gate usable:

* **Shortest opening** drops runs that are too short: a cough doesn't open the
  microphone.
* **Lookahead** opens the gate before speech starts. This is only possible
  because processing is offline — a real-time gate cannot open before the
  sound has arrived, which is why words go missing.
* **Hold** keeps the gate open after speech, so the tail of a sentence and the
  breath stay in.
* **Shortest duck** prevents dips under half a second: those read as clicks,
  not ducking.

### Order: process, export, edit

In that order, and for these reasons:

**Microphone audio cannot lose sync in Final Cut.** It goes into the export
inside the multicam clip (`mc-source srcEnable="audio"`), so picture and sound
move together no matter how you edit.

**Room tone can.** It is a connected clip on lane −1, because `mc-source` has
no level control. If you remove a range from the timeline and close the gap,
the storyline shortens but the connected clip does not — the room tone shifts
by the deleted amount. Blade it at the same point, or leave it off if you plan
to edit heavily.

**Exporting mid-processing is intact but unprocessed.** Files are written
through a temporary, so a half-written file is never visible — but the export
only references finished ones, so anything still running stays raw audio. You
get a warning after the export button.

**A new export does not carry your Final Cut edits.** It is a new project. So
run processing to completion before you export and start editing.

If you have already imported and want the processed audio, **relink** the
microphone assets in Final Cut to the `[mix]` files. Same length, same start
times, so relinking is safe and your edits survive.

## Limitations

Video playback and waveform drawing are out of scope for this version.

A multicam source produces a multicam edit and an ordinary source a flat edit.
The form follows the source and cannot be switched mid-edit.

## When something doesn't work

| Message or symptom | Cause |
|---|---|
| `ffmpeg is missing from the path` | `brew install ffmpeg` |
| `File not found on disk` in the track list | The XML points at a path that doesn't exist: the material moved after the export, or the export points at proxies. Relink in Final Cut and export again. |
| `No project or synchronised clip found in the XML` | What was exported was an event, for example. Select a synced clip or a project before exporting. |
| `The wide shot and the microphones share no common time` | The roles point at media that don't overlap on the timeline. |
| The bar looks right but Final Cut doesn't | Check the sequence frame rate. It is probed from the media when any video file is readable, so a stale XML format can't force 25 fps; if the media was missing at load, relinking repairs it. |
| Envelopes are recomputed every time | The cache key includes the modification time. A network volume that rewrites timestamps will never hit the cache. |

## Tests

```
uv run pytest
```

The export is validated against Final Cut's own DTD when Final Cut is
installed — our reader accepts far more than the importer does.

The interface has a smoke test: every render function and every event handler
runs in a stub DOM, in both languages, driven by the state the server actually
produces. It fails if any top-level function is never called, so new code
cannot arrive untested. Node is optional locally — the test skips without it —
but CI requires it.

Test material is synthesised with ffmpeg: sine bursts at known positions, so
the decision can be checked without real footage (`tests/make_fixture.py`).

## Roadmap & Contributing

Looking to contribute? Supporting additional NLEs like **Blackmagic DaVinci Resolve** and **Adobe Premiere Pro** is planned. Because the audio and cut decision engines are decoupled from XML generation, adding new interchange formats is a great, self-contained project for contributors.

See [`ROADMAP.md`](ROADMAP.md) for details and how to get started.

## Licence

MIT — see [`LICENSE`](LICENSE).
