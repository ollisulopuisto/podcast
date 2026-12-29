# Changelog

## [Unreleased]

### Added
- On an Apple silicon Mac the aligner's model runs on the GPU (PyTorch MPS). On a busy M1 Max 2.9 minutes of synthetic Finnish took 50 and 35 s instead of 81 and 71 s, and all 276 word times were the same as the CPU's. Real recordings have not been measured. If the GPU fails, for example for lack of memory, the CPU takes over with a warning.
- `make_aligner(device=...)` or `WORDALIGN_DEVICE` (`cpu`, `cuda`, `mps`) chooses the device; one that is not there is an error. `scripts/ab/align_bench.py` compares the CPU, MPS and MLX.

### Fixed
- `make_aligner` runs the model on CUDA when it is available, on the CPU otherwise. On Colab it ran on the CPU and did not finish four one-hour tracks in 3 h.

## [2026.10.19.1] - 2026-10-19

### Added
- The aligner core, moved out of `podcast-magic` (`transcribe/align.py`) into one shared file so
  `colab-transcribe` can upload it to Colab. Behaviour is unchanged; the app's alignment tests
  run through it. New: `refined` (rows to word dicts), `run_jobs` and a command line for Colab.
