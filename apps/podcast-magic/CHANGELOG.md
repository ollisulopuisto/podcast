# Changelog

What each version contains, for the person releasing or installing it. Starts at
2026.12.24.1; for earlier versions see the git log.

The version is CalVer, `YYYY.M.D.N`.

## [Unreleased]

## [2026.12.25.1] - 2026-12-25

Also contains 2026.12.24.2 below, which had no release of its own.

### Security
- **Text from a session is always shown as text.** The page runs only the app's own scripts and connects only to the app itself, and other web pages cannot show the app inside themselves.
- Windows: a folder with a curly apostrophe in its name (Olli’s) is passed to the file dialogs as plain text.
- **The bundled ffmpeg is version 8.1.3** (jellyfin-ffmpeg) on every system, instead of one from 2023. It reads every audio file you open, so its fixes matter. It is under the GPL; `FFMPEG.txt` beside it says where the source is.

### Fixed
- **The packaged app opens.** On every system, all packaged versions but 2026.10.26.1 ended with an error before showing anything: the build started a file that only works as part of the program. No build step had ever tried to open the app; now each one does.
- **Transcribing no longer ends the Mac app.** It was signed without the permission macOS requires for code compiled while running, which Whisper's word times use, and macOS stopped the program.
- Parakeet Ultra and Orukeet were in the package but could not start. Orukeet's own runtime is a separate installation and has not been tried with the packaged app.
- From source: "Correct word starts" after Whisper could end the program on a Mac that has another OpenMP library installed (Miniconda, for example).

### Changed
- **Silencing is much faster.** With the level check, three one-hour tracks took 123 s and take 21 s on an M1 Max. In a session already cut into many pieces, the preview after moving a slider takes 0.3 s instead of 10 s. The result is the same.
- **The window opens sooner.** The audio library is loaded when audio is processed, not at the start.
- **A smaller download for the Mac:** about 280 MB instead of 466 MB. The app is packed from its own dependencies only, and the disk image uses a tighter format (macOS 10.15 or later).
- "Correct word starts" is now a declared part of the app (`--extra align` from source). It worked in the package only because another app in this repository happened to bring its library along.

## [2026.12.24.2] - 2026-12-24

### Added
- **Each microphone learns who is speaking.** In the learned mode the hand-edited start of a session teaches one small model per track to tell the microphone's owner from the others' leak. With too few examples the old rule runs, and the log says why.

## [2026.12.24.1] - 2026-12-24

### Security
- Other web pages can no longer reach the app's local server.
