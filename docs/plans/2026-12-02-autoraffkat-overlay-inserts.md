# Autoraffkat Overlay Inserts V1 Plan

**Status:** plan only, no code. Opened for review; do not merge until the owner approves the plan.

**Goal:** Let the editor place overlays (images and videos) and opening/end title graphics directly inside Autoraffkat on the auto rough cut, and have them appear in both outputs, the rendered video and the FCPXML export, without a Final Cut round-trip.

**Context:** Today, connected clips and titles sitting on a multicam clip in the source FCPXML are silently ignored by the reader (`packages/fcpxml/src/fcpxml/read.py`) and dropped from the export; the spine-title count is tracked internally but never shown. That silent loss is a real bug, but the owner's workflow answer (2026-12-02) reframed the feature: overlays are added inside Autoraffkat at render time, not carried over from Final Cut.

---

## Decisions (owner, 2026-12-02)

1. **Markers on the rough cut.** The editor clicks the auto rough-cut timeline, drops an INSERT marker, picks a file, and it renders there. Markers persist in the Autoraffkat project, so re-rendering the same cut keeps every insert.
2. **Images and videos.** An insert can be a still image (duration set by hand) or a video file (duration = file length).
3. **Opening/end titles with automatic alpha detection.** The title file is probed for an alpha channel. Alpha present: composite over the first (opening) or last (end) seconds of the show; movie length unchanged. No alpha: place as a separate clip before/after the show; the movie gets longer. The render report states which branch ran.
4. **Muted overlay audio in V1.** Overlaid clips (inserts and alpha titles) render silent. This is a V1 scope limit, not a permanent design: the insert record keeps its source file reference, and later audio support is additive (route the file into the speechmix sum as its own source so ducking and the true-peak ceiling apply). In FCPXML, V1 inserts are written video-only (`srcEnable="video"`, the same pattern the wide panel uses).
5. **FCPXML output stays first-class.** Inserts are written as connected clips on lane 5+ (lanes 1-3 and the negative mic/music lanes are already allocated; see `finalcut/write.py`), positioned straight from marker program times. Titles follow their branch: alpha title as a connected clip over the start/end, no-alpha title as a separate spine clip. The exported project and the rendered movie match.
6. **Auto-snap for image inserts (confirmed verbatim by the owner).** The marker is a rough position. In-point: snap to the next underlying edit at or after the marker, then delay by a beat (tunable, default a few seconds). Out-point: if the natural end lands on or near an underlying cut, snap to exactly that cut; if an underlying cut arrives first, the image cuts out slightly before it (small tunable margin). The underlying edit points are already known to the writer, so snapping is a lookup, not detection. Snap is computed at render/export time, so a re-decided cut re-snaps every image automatically.
7. **Hard cut is the default for inserts.** Images and videos cut in and out with no transition unless the editor sets a fade on that insert.
8. **Title graphics fade by default.** 10 frames in, 8 frames out at the project rate (inside the broadcast 8-15 frame range, see Sources), tunable project-wide and overridable per graphic. The out-fade completes on the snapped out-cut; it never rides across the underlying edit.
9. **Render report.** Every insert and title is listed: kept, snapped times, fade branch, alpha branch, and anything that no longer matches after a re-decide.

## Pipeline assessment (from code reading; nothing executed)

The pipeline today: `finalcut/write.py` decides the cut and emits both the FCPXML and a matching `Shot` list. `render.py:flatten()` resolves lanes by replacement (a higher-lane shot *replaces* what is under it; there is no alpha compositing anywhere except panels/square stacks, which overlay full-frame pieces onto a black frame). Two video backends behind `render.py:video_backend()`: AVFoundation on macOS (`render_av.py`, one `AVMutableComposition`, transform ramps per shot, hardware decode/scale/encode, one pass, ~11-16x realtime) and ffmpeg elsewhere (per-shot mpegts pieces, `h264_videotoolbox` if present else libx264, concat-copy join). Audio is separate: speechmix sums processed stems with pan/mute envelopes, AAC 256k with a true-peak ceiling, muxed with `-c copy`. No video file contributes audio today.

Impact: cut logic untouched; the core change is a new overlay shot kind that bypasses `flatten()`'s replace semantics and reaches both backends as a compositing layer. Performance stays bounded (AVFoundation one pass; ffmpeg per-piece with one extra decode for covered pieces only). Encode path unchanged. The genuinely new pipeline element, overlay audio, is deferred by decision 4.

## File-by-file change plan

- **`model.py` / `project.py`**: new persisted `Insert` record (id, rough marker time, source file, kind image/video/title-opening/title-end, duration for images, per-insert fade override). Project file format addition with a default-empty list so old projects load unchanged.
- **New `overlays.py`**: pure logic, unit-testable. Snap rules (decision 6) against the writer's cut list; alpha probe via `probe.py`'s ffprobe wrapper (pixel format / codec: ProRes 4444, HEVC+alpha, VP9, yuva420p); per-insert resolution into concrete program-time spans with fade parameters; the render-report entries.
- **`render.py`**: extend `Shot` (or a sibling record) with an overlay layer that `flatten()` passes through untouched; composite in the ffmpeg backend with `fade=...:alpha=1` + `overlay`, following the existing `_panel_graph` pattern; images looped to their span, videos seek + fps-match. No-alpha titles become extra concat pieces at the join step.
- **`render_av.py`**: extra composition tracks per insert with their own layer instructions; `setOpacityRampFromStartOpacity:toEndOpacity:timeRange:` for fades (the class already controls opacity at line 266). Images as still-frame tracks. Verifiable only on a Mac.
- **`finalcut/write.py`**: write resolved inserts as connected clips on lane 5+ with opacity `keyframeAnimation` for fades (existing pattern at lines 1024/1193/1862); titles per their branch; `srcEnable="video"` on all V1 inserts.
- **`server/app.py` + `server/static/`**: marker placement UI on the rough-cut timeline (click, file picker, duration for images, fade option), the insert list, and the render report display. Follows the existing browser-canvas UI.
- **`i18n.py`**: fi + en strings for all new UI. **`CHANGELOG.md`**: en + fi entries. **`ROADMAP.md`**: move "Inserts/B-roll" from planned to in-progress.
- **`audio/mix.py`**: no change in V1; a comment documenting decision 4 and the designed extension point.

## Test plan

- `tests/test_overlays.py`: snap rules against synthetic cut lists (in-point beat, out-on-cut, out-before-cut, tolerance edges, re-decide re-snap); alpha-probe parsing from canned ffprobe JSON; report entries.
- `tests/test_render_overlay.py`: ffmpeg-path compositing on generated fixtures (image span, video span, fade alpha ramp), skipped where ffmpeg is unavailable, per existing suite conventions.
- FCPXML writer tests: lane 5+ connected clips at the right offsets/durations, opacity keyframes parse back through `packages/fcpxml`, `srcEnable="video"` present.
- API/UI smoke tests next to the existing `test_api_v1.py` style: place marker, list inserts, report rendering.
- i18n completeness test (existing harness), ruff, full Autoraffkat suite per `CONTRIBUTING.md`.
- **Not covered here, needs the owner's Mac:** AVFoundation rendering of overlays/fades, Final Cut import of lane 5+ clips and opacity keyframes, straight vs premultiplied alpha fringe check over bright and dark footage.

## Risks

1. **Alpha correctness differs by backend** (straight vs premultiplied); visual check on the owner's Mac before trusting output.
2. **AVFoundation path cannot be tested in CI/Linux**; first run on the owner's Mac is the test.
3. **`flatten()` regression** could silently drop overlay shots; the pass-through is covered by a dedicated test.
4. **Re-decide drift**: markers are rough by design, but a re-decided cut can leave an insert over unrelated content; mitigated by re-snap plus the report listing, and by an explicit "no longer matches" state rather than silent movement.
5. **FCPXML opacity keyframe shape** needs one Final Cut import test; the writer pattern exists but this exact param has not been imported before.

## Open questions

1. Fade defaults for title graphics: 10 in / 8 out as proposed, or owner's numbers?
2. Snap tunables (beat length, end margin, snap tolerance): project settings with defaults, or per-insert only?
3. Should the cheap drop-count warning for FCP-side connected clips (the original silent-loss bug) ship in the same PR or separately?
4. V1 marker UI: click-on-timeline plus a small popover as sketched, or a plain list with time fields first?

## Sources (fade research, 2026-12-02)

- https://addaly.com/learn/video-editing/cutaways-and-inserts (cutaway/insert practice: cut on a reason, ~2 s rule, program audio runs under)
- https://titlo.io/blog/animated-lower-thirds (8-15 frame entrances at 30 fps, exit <= entrance, exit timed to the cut, hold = reading time, straight vs premultiplied alpha)
- https://www.backstage.com/magazine/article/video-transitions-75727/ (dissolve = passage of time; length correlates with signified time)
- https://www.premiumbeat.com/blog/secret-of-dissolve-transition/ (dissolve semantics: scene/time change)
- https://creativeglossary.com/film/dissolve (classic lab dissolves fixed at 24 or 48 frames)
