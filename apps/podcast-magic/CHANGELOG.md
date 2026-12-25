# Changelog

What each version contains, for the person releasing or installing it. Starts at
2026.12.24.1; for earlier versions see the git log.

The version is CalVer, `YYYY.M.D.N`.

## [Unreleased]

### Fixed
- **The packaged app opens.** On every system, all packaged versions but 2026.10.26.1 ended with an error before showing anything: the build started a file that only works as part of the program. No build step had ever tried to open the app; now each one does.
- **Transcribing no longer ends the Mac app.** It was signed without the permission macOS requires for code compiled while running, which Whisper's word times use, and macOS stopped the program.
- Parakeet Ultra and Orukeet were in the package but could not start. Orukeet's own runtime is a separate installation and has not been tried with the packaged app.
- From source: "Correct word starts" after Whisper could end the program on a Mac that has another OpenMP library installed (Miniconda, for example).

### Changed
- **A smaller download for the Mac:** 260 MB instead of 466 MB. The app is packed from its own dependencies only, and the disk image uses a tighter format (macOS 10.15 or later).
- "Correct word starts" is now a declared part of the app (`--extra align` from source). It worked in the package only because another app in this repository happened to bring its library along.

## [2026.12.24.2] - 2026-12-24

### Added
- **Each microphone learns who is speaking.** In the learned mode the hand-edited start of a session teaches one small model per track to tell the microphone's owner from the others' leak. With too few examples the old rule runs, and the log says why.

## [2026.12.24.1] - 2026-12-24

### Security
- Other web pages can no longer reach the app's local server.
