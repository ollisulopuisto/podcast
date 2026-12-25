# Changelog

All notable changes to the silencelearn package are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to Calendar Versioning (CalVer).

## [Unreleased]

### Changed
- **A session that is really cut is looked up from the index too.** The index of a track's pieces was given up when two of them overlapped, and in a cut track they do: start plus length, as a floating-point number, is often a hair past the next start. Then every lookup went through all the pieces. The index now handles overlaps, and the piece it finds is the same as before. It is public: `RegionLookup`.

### Added
- **`Voice`: each microphone learns who is speaking.** `calibrate` now also fits one small logistic model per track from the hand-edited part: words in muted regions are other people, words left unmuted are the microphone's owner. It looks at the word's level and at how far it rises above the leak expected from each other microphone, so microphones that leak differently no longer share one decibel limit. `Calibration.voice` has `share(mine, others)` (0 to 1) and `owns(...)`; with too few examples (`MIN_VOICE_WORDS` of each kind), or marks that do not separate, it is `None` and `voice_note` says why. The old threshold and gap limit are still computed. Measured on constructed three-microphone conversations only; the table is in the module. No real hand-edited session was available. The method follows [CleanSlate](https://github.com/Today20092/podcast-bleed-reducer) (MIT, Copyright (c) 2026 CleanSlate contributors); the code is our own.
- **`calibrate_clips`: learn from clips, with no words.** For an editor that has clips (a stretch of a media file, muted by the user or not) and level windows, but no transcript. `Clip(ref, start, end, muted)` examples and a `Levels` source (`level` and `missing`, no `words`). Muted clips give the threshold as before (`PERCENTILE` of the windows plus `MARGIN_DB`, adjacent muted clips of one file merged, at least `MIN_SECONDS`); unmuted clips give the speech level and the guard (the threshold must stay `GUARD_DB` below it, else "vaimennettiinko puhetta?"). A kept clip holds pauses, so the speech level is the upper quarter of its windows, not the lower. The guard needs `MIN_SPEECH_WINDOWS` kept windows. `Calibration` gets `unmuted_frames` and `kept_share` (the share of the kept windows at or above the threshold). No leak gap and no ceiling clamp: they need words and other tracks. The new numbers are taste values, not measured.

### Fixed
- **The speech guard no longer measures noise words as speech.** The guard that refuses a learned threshold compared it with the 25th percentile of the first 400 transcribed words, which include noise-floor words, so valid thresholds were refused (07 uutiset: Perttu and Olli). The speech level is now the quietest quarter of the words the user left unmuted before the horizon; without such words it is the upper quarter of the transcribed words. `Calibration.speech_p25` is renamed `speech_level`.
- **Adjacent muted pieces are one block.** One turn cut into many muted regions counted as many tiny regions, each too short for a measurement window. Pieces closer than `BLOCK_GAP` are merged before `MIN_SECONDS` and the windows are counted.
- Ported from PR 57, written before the library was extracted. The numbers (25th/75th percentile, 0.01 s) are from that PR's measurements and were not re-measured here.

## [2026.10.12.1] - 2026-10-12

### Added
- The threshold calibration from podcast-magic's `silence/calibrate.py`, extracted so podcast-magic and colab-transcribe share one implementation instead of a copy and a drift test: threshold from the muted stretches, leak from other tracks, the speech guard, the cap from words left unmuted, and the learned gap limit.
