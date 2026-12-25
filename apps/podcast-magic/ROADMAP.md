# Roadmap: podcast-magic

What is open. What each version contains is in [`CHANGELOG.md`](CHANGELOG.md).

## Not verified

- **A real episode in the packaged app.** A minute of synthetic speech on two tracks was transcribed
  (Whisper on the GPU) and silenced in the Mac package on 2026-12-25, with only its own ffmpeg in
  reach. The other engines are run in the build as far as they go without a model
  (`--selftest-engines`).
- **Orukeet's own runtime under the signed app.** It is installed separately, and the hardened
  runtime may refuse a library someone else signed. Allowing that needs the entitlement
  `disable-library-validation`, which weakens the app: the owner decides.
- **"Correct word starts" with torchaudio 2.11.** Its accuracy was measured with 2.8.
- **A learned speaker on a real session.** Tested with synthetic tracks only; a Hindenburg session
  whose start has been muted by hand is needed.
- **Windows:** the package is built and its engines are run in CI. Nobody has used it.

## Open

- The Linux package is 3.1 GB, because it carries PyTorch with CUDA. The processor-only build
  would do for the aligner.
- Updates from inside the app (autoraffkat has Sparkle).
- Pull requests do not run the tests on Windows; a release build does. A test with a wrong path
  passed for a day because of it (2026-12-25).
