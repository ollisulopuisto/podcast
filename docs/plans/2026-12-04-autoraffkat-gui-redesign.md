# autoraffkat GUI redesign: direction A and control audit

Status: design only, no code. Direction approved by Olli 2026-12-04 ("A looks
like a good direction"). Wireframe: private Artifact
https://claude.ai/artifact/Ks47FbmxvkvP5YshFKmvdz (not rendered-checked).

## Requirements (Olli)

- The basic controls take 4-5 screens today; they must not.
- Keep all functionality.
- Apple-like: defaults are good, details out of the way, macOS-style chrome.

## Direction A

One window, no page scroll. Unified toolbar. Left: still frame, in/out
controls, timeline or cut list. Right: inspector with a segmented control
(People, Cut, Sound, Package, Project). Each setting is one row (name, value,
switch); its sliders open on demand. Media import is a sheet.

## Audit against main (c7e928b)

Read from `server/static/index.html`, `app.js` (including `SHORTCUTS`) and the
setting dataclasses. "OK" = has a place in the wireframe. "Partial" = a
stand-in or incomplete. "Missing" = no place yet.

| Area | Control | In A |
|---|---|---|
| Toolbar | Import media, Open XML, Reload, Find files | OK (File menu) |
| Toolbar | Undo, redo, history branches, Trailer | OK |
| Toolbar | Render, export target, Export XML | OK |
| Toolbar | Stop render, render progress | Missing |
| Global | Command palette (Cmd+K) | Missing |
| Global | Status line, error banner, exported path | Missing (only the missing-files banner) |
| Global | Open in Final Cut, reveal in Finder | Missing |
| Global | Drop files on the window | Missing |
| Global | Language, keyboard shortcuts | OK (Project tab) |
| Import | Reference, window, add, estimate, listen, import | OK |
| Import | Offset fields, per-mic listen, sync timeline, video preview, progress | Partial |
| People | Who is visible, context shot, seating order and reset | OK |
| People | Add a person without a mic (per camera) | Partial |
| People | Speaker name, sensitivity, gain | OK |
| People | Thumbnails, media details, track roles, missing-file notes per track | Missing |
| People | Sync result on track cards (#311, open) | Missing |
| Cut | Rhythm; min shot, lead, hang, confirm; reset | OK |
| Cut | Long turn, overlapping speech (rules and sliders) | OK |
| Cut | Speech from picture, cut on movement, panning | OK |
| Cut | Reaction shots and sliders, micro-movement style | OK |
| Cut | Vertical, layout, wide in reactions | OK |
| Cut | Measurement progress and results text | Missing |
| Sound | Process mics; silence (3), ducking (9), de-click, room tone | OK |
| Sound | Run, stop, cancel, stale/running states | Partial |
| Sound | Plug-in: choose, parameters, own window, workers | Partial |
| Sound | De-bleed measured results | Partial |
| Sound | Loudness: preset or custom, programme target, trim preview | Partial |
| Sound | High-pass, peak, leveler, gain trim | OK |
| Sound | Per-row reset | Missing (one Restore Defaults) |
| Package | Intro, outro, credits: mode and file | OK |
| Package | Intro, outro, credits: text and duration | Missing |
| Package | Credits placement, keep music level | OK |
| Package | Beds: "throughout" mode and file | Missing |
| Inserts | The whole panel: add image/video, time, duration, status, remove | Missing |
| Timeline | Mark in/out, numeric range, clear, shot count | OK |
| Timeline | Zoom, pan, whole programme, zoom note, legend | Missing |
| Timeline | Cut list | Partial (no end column) |
| Project | Name, settings in file name, paths | OK |

Setting fields with no control in `app.js` today, so none is needed:
`compound_audio`, `master_db`, `reaction_detector`, `reaction_threshold`, the
`reaction_*` score weights, `rider`, `rider_max_db`, `program_lufs` and the
other `program_*` limits. (Checked by name only.)

## Open

- Place the Missing and finish the Partial rows. Inserts is the largest.
- Check the window at 1280x800 and smaller; check the sheet and menus.
- Prior-art search before building.
- Issues to design around: #296 (menu closes on poll redraw), #297 (stuck
  progress bar).
- Implementation plan, then code test-first; `tests/ui_smoke.js` must keep
  covering every function.
