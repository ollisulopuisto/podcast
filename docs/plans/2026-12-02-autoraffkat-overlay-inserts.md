# Autoraffkat Overlay Inserts V1 Plan

**Status:** plan only, no code. Revision 2, after an independent review (PR comment 7344461297). Do not merge until the owner approves the plan.

**Revision 2 summary:** markers now anchor to source time, not program time; the no-alpha title branch is deferred out of V1 (owner to confirm); stills in AVFoundation use a pre-rendered clip; the opacity/fade work is stated as new code, not reuse; alpha probe, snap fallback, vertical, aspect, lanes, attach point and test-plan corrections added. Owner decisions are unchanged.

**Goal:** Let the editor place overlays (images and videos) and opening/end title graphics directly inside Autoraffkat on the auto rough cut, and have them appear in both outputs, the rendered video and the FCPXML export, without a Final Cut round-trip.

**Context:** Today, connected clips and titles sitting on a multicam clip in the source FCPXML are silently ignored by the reader (`packages/fcpxml/src/fcpxml/read.py`) and dropped from the export; the spine-title count is tracked internally but never shown. That silent loss is a real bug, but the owner's workflow answer (2026-12-02) reframed the feature: overlays are added inside Autoraffkat at render time, not carried over from Final Cut.

---

## Decisions (owner, 2026-12-02)

1. **Markers on the rough cut.** The editor clicks the auto rough-cut timeline, drops an INSERT marker, picks a file, and it renders there. Markers persist in the Autoraffkat project, so re-rendering the same cut keeps every insert.
2. **Images and videos.** An insert can be a still image (duration set by hand) or a video file (duration = file length).
3. **Opening/end titles with automatic alpha detection.** The title file is probed for an alpha channel. Alpha present: composite over the first (opening) or last (end) seconds of the show; movie length unchanged. No alpha: the original decision was a separate clip before/after the show (movie gets longer). **Revision 2: that branch is deferred out of V1, see "No-alpha titles" below; the owner must confirm.** The render report states which branch ran.
4. **Muted overlay audio in V1.** Overlaid clips (inserts and alpha titles) render silent. This is a V1 scope limit, not a permanent design: the insert record keeps its source file reference, and later audio support is additive (route the file into the speechmix sum as its own source so ducking and the true-peak ceiling apply). In FCPXML, V1 inserts are written video-only (`srcEnable="video"`, the same pattern the wide panel uses).
5. **FCPXML output stays first-class.** Inserts are written as connected clips on lane 4 (lanes 1-3 and the negative mic/music lanes are already allocated; see `finalcut/write.py`), positioned from the program times derived at export from each marker's source anchor (decision 10). Alpha titles are connected clips over the start/end. The exported project and the rendered movie match. Lane choice: see "Lanes" below.
6. **Auto-snap for image inserts (confirmed verbatim by the owner).** The marker is a rough position. In-point: snap to the next underlying edit at or after the marker, then delay by a beat (tunable, default a few seconds). Out-point: if the natural end lands on or near an underlying cut, snap to exactly that cut; if an underlying cut arrives first, the image cuts out slightly before it (small tunable margin). The underlying edit points are already known to the writer, so snapping is a lookup, not detection. Snap is computed at render/export time, so a re-decided cut re-snaps every image automatically.
7. **Hard cut is the default for inserts.** Images and videos cut in and out with no transition unless the editor sets a fade on that insert.
8. **Title graphics fade by default.** 10 frames in, 8 frames out at the project rate (inside the broadcast 8-15 frame range, see Sources), tunable project-wide and overridable per graphic. The 10/8 numbers are taste informed by blog-level guidance (see Sources), not measured or standardised; they are defaults to be judged by eye. The out-fade completes on the snapped out-cut; it never rides across the underlying edit.
9. **Render report.** Every insert and title is listed: kept, snapped times, fade branch, alpha branch, and anything that no longer matches after a re-decide.

10. **Marker anchor (revision 2, review point 1).** A marker stores a stable anchor: the underlying source file and source time at the clicked program position (and the transcript word when a transcript exists), plus the rough program time only as a display hint. Program time is derived at render/export from the current decided cut. If the anchored source moment was cut out by a re-decide, the insert is not moved silently: it becomes "no longer matches" in the report and is skipped until the editor re-places it. Re-decide therefore keeps inserts on the same content, which is the point of the marker.

## Revision 2: points added after review

### No-alpha titles (review point 2, owner's concat idea)
**Existing code to build on:** `package.py` already has `TitleCard` intro/outro (and credits) settings, modes `off`/`file`/`generated`, with an alpha movie placed as a connected clip on `TITLE_LANE` 3 inside the programme range. `render.py` draws no cards (no card or title handling there), so today the cards exist in the FCPXML only. The title work extends `TitleCard`; it does not add a parallel record.

**Owner's proposal (2026-12-02):** leave the main render alone, then concatenate a start and an end clip around it. Assessment from code reading (nothing run):

- **Video, both backends: yes, cheap.** `render_program` draws the main parts, then `join()` concatenates mpegts parts with `-c copy`. The AVFoundation and ffmpeg backends both return a parts list, so a pre and a post piece are two more entries, normalised to the same size, fps, pixel format and encoder settings as the parts (re-encode the title once with `encoder()`). The main loop, `Shot` list, `flatten()` and `program_start`/`total_frames` stay unchanged.
- **Audio: yes, with explicit silence.** Audio is a separate wav (`render_audio`, from `program_start`, length `seconds`) encoded to AAC and muxed with `-c copy`. Pre and post silence of exactly the title length (frame-rounded) goes into the wav (or an AAC-matched silent piece); V1 titles are muted anyway (decision 4). Without it the audio starts at 0 under the title.
- **Loudness: unaffected.** Silence is below the absolute gate of integrated LUFS and adds no peak, so `program_lufs` and the AAC true-peak step on the main programme stay valid. They are measured on the main programme only, as today.
- **`program_range`: unchanged.** In/out marks refer to the main programme timeline; the title pieces sit outside it.
- **Captions and chapters:** the autoraffkat code has no chapter writer, and no subtitle sidecar is written by the render (the `--captions` argument in `package.py` only feeds generated cards). Any downstream tool that reads the final MP4 (for example the shorts picker) sees every time shifted by the pre-clip length; that offset must be reported in the render report.
- **FCPXML: this is the expensive part.** A single timeline with a title clip prepended on the spine needs every programme offset shifted by the pre-clip length. Offsets are derived as time minus `program_start` at about 14 `offset=` sites in `finalcut/write.py` (spine, reaction lanes, mics, music, cards), plus markers and connected-clip attachment. Doable as one constant `lead` threaded through, but it touches all of them and risks the render/XML drift the one-`Shot`-list design exists to prevent. The post-clip (end title) needs no shift, only a longer spine. Alternative considered and not chosen: an opaque lane-3 cover.
- **AVFoundation `HALVES` split:** unaffected, since titles are outside the drawn programme.

**Decision (owner): FCPXML option A (lead offset), V1 alpha only, V1.1 no-alpha.** Assessment verdict was: partial yes. The render side (video, audio, loudness, `program_range`) is cheap and leaves the main loop alone. FCPXML parity costs a `lead` offset through about 14 sites, or a documented difference. V1 proposal: alpha titles only (as `TitleCard` already works); the no-alpha branch becomes V1.1 using the concat approach for the render, with FCPXML option A (decided, open question 5). Untested: AAC priming at the concat seam (a gap or click at the join), which needs a listening check; concat of the normalised title piece on both backends.

### Stills in AVFoundation (review point 3)
`AVMutableComposition` does not accept a PNG as a track. V1 approach: pre-render each still to a short video clip with ffmpeg (H.264 for opaque; ProRes 4444 for stills with alpha), cached beside the project, then insert that clip as an ordinary video track. Rejected for V1: `AVVideoCompositionCoreAnimationTool`, because it adds a second rendering model beside the current per-layer instruction path and is hard to verify without a Mac. This is the riskiest piece and can only be verified on the owner's Mac; it is called out as such in risks. The ffmpeg backend loops the still natively.

### Alpha detection (review)
A pix_fmt-only probe is not enough: VP9 alpha WebM reports `yuv420p` and signals alpha through the `alpha_mode` stream tag; ProRes 4444 reports an `a`-bearing pix_fmt such as `yuva444p12le`; PNG reports `rgba`. The probe checks pix_fmt for an alpha component, the `alpha_mode` tag, and a codec allow-list. Apple HEVC-with-alpha may not decode in ffmpeg at all: "unsupported" behaviour is defined as: if the decoder fails a one-frame trial decode, the file is refused at marker time with a message naming the codec. It is never treated as opaque silently. Probe code lives next to `probe.py` and is tested on canned ffprobe JSON plus small generated fixtures.

### Snap targets and the no-nearby-edit case
Snap targets are cuts of the primary picture sequence (speaker/shot changes on the base lane). Reaction and wide-lane (lane 1/2) boundaries also count, because they change what is on screen; this is the default and is listed per insert in the report. A monologue can go minutes without an edit, so: maximum snap distance (default 8 s, tunable). If no target is within it, the marker's own time is used for the in-point (plus no beat), and the out-point is in-point plus the image duration; the report says "no edit nearby, placed at marker". Snap tolerance for "at a cut" stays a separate tunable.

### Vertical 9:16, layouts and stacks
V1 is horizontal only. In vertical export and in layout/panel exports, inserts are not rendered and the report says so; the project refuses to place an insert when the export is vertical or a layout with panels. Deferred explicitly to a later version, which must decide which panel or the full frame an insert covers; the ROADMAP Inserts section (fit to 9:16) stays open.

### Aspect mismatch
V1 fills the frame with a centre crop for images and videos whose aspect differs from the project (Spatial Conform "fill" behaviour, same as the existing picture path). Deferred: fit with blurred background, picture-in-picture, and Ken Burns zoom/pan on stills (all in the ROADMAP list).

### Lanes
Lanes 1-3 (wide/reactions, layout reactions, title cards) and the negative audio lanes are in use. **Decided (owner, 2026-12-02): inserts use lane 4, contiguous, no gap.** An insert on lane 4 draws over everything below, including title cards on lane 3. **Rule: no insert is placed over title-card time** (intro/outro/credits spans from `TitleCard`); an insert that would overlap one is shortened to end before the card or, if nothing remains, skipped, and the render report lists it. Two inserts cannot overlap on lane 4 (connected clips on one lane may not overlap); the snap pass keeps them apart. `flatten()` (`render.py`, around line 203) treats every shot with `lane != 0` as a replacing overlay, so inserts must not be `Shot`s with a lane; they travel as a separate overlay list that `flatten()` never sees. A named test (below) asserts that adding inserts leaves `flatten()` output byte-identical.

### Attach point in FCPXML
Connected clips attach to a spine clip and can drift under a ripple edit in Final Cut (ROADMAP and `CLAUDE.md`, "Reaction shots"). The plan attaches each insert to the spine clip under its derived in-point with the offset inside that clip, same as reaction clips, and records the drift risk. Whether a nested clip avoids drift is unsettled until an import test on the owner's Mac.

## Pipeline assessment (from code reading; nothing executed)

The pipeline today: `finalcut/write.py` decides the cut and emits both the FCPXML and a matching `Shot` list. `render.py:flatten()` resolves lanes by replacement (a higher-lane shot *replaces* what is under it; there is no alpha compositing anywhere except panels/square stacks, which overlay full-frame pieces onto a black frame). Two video backends behind `render.py:video_backend()`: AVFoundation on macOS (`render_av.py`, one `AVMutableComposition`, transform ramps per shot, hardware decode/scale/encode, one pass, ~11-16x realtime) and ffmpeg elsewhere (per-shot mpegts pieces, `h264_videotoolbox` if present else libx264, concat-copy join). Audio is separate: speechmix sums processed stems with pan/mute envelopes, AAC 256k with a true-peak ceiling, muxed with `-c copy`. No video file contributes audio today.

Impact: cut logic untouched; the core change is a new overlay shot kind that bypasses `flatten()`'s replace semantics and reaches both backends as a compositing layer. Performance stays bounded (AVFoundation one pass; ffmpeg per-piece with one extra decode for covered pieces only). Encode path unchanged. The genuinely new pipeline element, overlay audio, is deferred by decision 4.

## File-by-file change plan

- **`program_range.py`**: unchanged in V1 (the no-alpha branch that would shift it is deferred); insert spans are clamped to the programme in/out range and inserts outside it are listed as outside range.
- **`model.py` / `project.py`**: new persisted `Insert` record (id, source anchor file + source time (+ transcript word), display-hint program time, source file, kind image/video/title-opening/title-end, duration for images, per-insert fade override). Project file format addition with a default-empty list so old projects load unchanged.
- **New `overlays.py`**: pure logic, unit-testable. Snap rules (decision 6) against the writer's cut list; alpha probe via `probe.py`'s ffprobe wrapper (pixel format / codec: ProRes 4444, HEVC+alpha, VP9, yuva420p); per-insert resolution into concrete program-time spans with fade parameters; the render-report entries.
- **`render.py`**: extend `Shot` (or a sibling record) with an overlay layer that `flatten()` passes through untouched; composite in the ffmpeg backend with `fade=...:alpha=1` + `overlay`, following the existing `_panel_graph` pattern; images looped to their span, videos seek + fps-match. No-alpha title pieces are not in V1.
- **`render_av.py`**: extra composition tracks per insert with their own layer instructions; `setOpacityRampFromStartOpacity:toEndOpacity:timeRange:` for fades. This is new code: `render_av.py` line 266 only calls `setOpacity_atTime_(0.0, ...)` to hide an empty span; no opacity ramp exists anywhere in the backend yet. Images via the pre-rendered still clip described above. Verifiable only on a Mac.
- **`finalcut/write.py`**: write resolved inserts as connected clips on lane 4; `srcEnable="video"` on all V1 inserts. Fades need an opacity (`adjust-blend` amount) element with keyframes. That is new: the existing `keyframeAnimation` uses at lines 1024 and 1862 are `adjust-volume`, and line 1193 is the `adjust-transform` scale. Nothing in the file writes opacity today. The new element must pass `xmllint --dtdvalid` against the FCPXML DTD and be import-tested in Final Cut.
- **`server/app.py` + `server/static/`**: marker placement UI on the rough-cut timeline (click, file picker, duration for images, fade option), the insert list, and the render report display. Follows the existing browser-canvas UI.
- **`i18n.py`**: fi + en strings for all new UI. **`CHANGELOG.md`**: en + fi entries. **`ROADMAP.md`**: move "Inserts/B-roll" from planned to in-progress.
- **`audio/mix.py`**: no change in V1; a comment documenting decision 4 and the designed extension point.

## Test plan

- Red-green order: each test file is written first and shown failing before its implementation lands, per the repo rule.
- `tests/test_flatten_passthrough.py`: with and without inserts, `flatten()` output is identical; inserts never enter `flatten()`.
- Anchor tests: re-decide the cut (move/remove the anchored source moment) and assert the insert follows the content, or reports "no longer matches" when cut out.
- Snap tests also cover: no edit within max distance, reaction/wide-lane cuts as targets, vertical/layout refusal.
- Alpha probe: VP9 `alpha_mode` case, ProRes 4444, PNG rgba, undecodable HEVC-alpha refusal.
- `tests/test_overlays.py`: snap rules against synthetic cut lists (in-point beat, out-on-cut, out-before-cut, tolerance edges, re-decide re-snap); alpha-probe parsing from canned ffprobe JSON; report entries.
- `tests/test_render_overlay.py`: ffmpeg-path compositing on generated fixtures (image span, video span, fade alpha ramp), where the ffmpeg binary can be missing, the test skips locally and CI runs a separate check that it did not skip (repo rule: CI does not skip, `CLAUDE.md`).
- FCPXML writer tests: lane 4 connected clips at the right offsets/durations, opacity keyframes parse back through `packages/fcpxml`, `srcEnable="video"` present.
- API/UI smoke tests next to the existing `test_api_v1.py` style: place marker, list inserts, report rendering.
- i18n completeness test (existing harness), ruff, full Autoraffkat suite per `CONTRIBUTING.md`.
- Code, comments and docstrings in this app are Finnish (`apps/autoraffkat/CLAUDE.md`); the implementation follows that, this plan stays English for the outside reviewer.
- Release: a CalVer bump via `scripts/bump_version.py autoraffkat` is a separate step that needs the owner's word; it is not part of the feature PRs.
- FCPXML opacity element: `xmllint --dtdvalid` check in addition to the parse-back test.
- **Not covered here, needs the owner's Mac:** AVFoundation rendering of overlays/fades, Final Cut import of lane 4 clips and opacity keyframes, straight vs premultiplied alpha fringe check over bright and dark footage.

## Risks

1. **Alpha correctness differs by backend** (straight vs premultiplied); visual check on the owner's Mac before trusting output.
2. **AVFoundation path cannot be tested in CI/Linux**; first run on the owner's Mac is the test.
3. **`flatten()` regression** could silently drop overlay shots; the pass-through is covered by a dedicated test.
4. **Re-decide drift**: addressed by the source anchor (decision 10): inserts follow their content, and an anchor whose content was cut out becomes an explicit "no longer matches" state, never a silent move.
5. **FCPXML opacity is new, not reuse.** No opacity or `adjust-blend` element is written today. It needs a DTD check and a Final Cut import test before anyone relies on it.
6. **Stills on AVFoundation** go through a pre-rendered clip, an untested approach; Mac-only verification.
7. **Connected-clip drift** under ripple edits in Final Cut.
8. **Alpha probe gaps**: codecs ffmpeg cannot decode (Apple HEVC alpha) are refused, not guessed.

## Open questions

1. Fade defaults for title graphics: 10 in / 8 out as proposed, or owner's numbers?
2. Snap tunables (beat length, end margin, snap tolerance): project settings with defaults, or per-insert only?
3. Resolved on review: the drop-count warning for FCP-side connected clips ships separately and first, as it fixes an existing silent loss.
4. Resolved on review: V1 marker UI starts as a plain list with time fields; click-on-timeline comes after.
5. **Decided (owner, 2026-12-02):** V1 supports alpha titles only (extending `TitleCard`), timeline duration unchanged. The no-alpha branch is V1.1: render-side concat of a start/end clip around the main render, and FCPXML option A, a `lead` offset (the pre-clip length) threaded through every programme offset in `finalcut/write.py` (about 14 `offset=` sites), so the FCP output stays one timeline with the extra clips prepended/appended.
6. **Decided (owner, 2026-12-02):** inserts on lane 4, contiguous, plus the no-insert-over-card-time rule (see "Lanes").

## Sources (fade research, 2026-12-02)

- https://addaly.com/learn/video-editing/cutaways-and-inserts (cutaway/insert practice: cut on a reason, ~2 s rule, program audio runs under)
- https://titlo.io/blog/animated-lower-thirds (8-15 frame entrances at 30 fps, exit <= entrance, exit timed to the cut, hold = reading time, straight vs premultiplied alpha)
- https://www.backstage.com/magazine/article/video-transitions-75727/ (dissolve = passage of time; length correlates with signified time)
- https://www.premiumbeat.com/blog/secret-of-dissolve-transition/ (dissolve semantics: scene/time change)
- https://creativeglossary.com/film/dissolve (classic lab dissolves fixed at 24 or 48 frames)
