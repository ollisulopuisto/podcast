# Changelog

## [Unreleased]

### Added
- Trial: `make_aligner(device="mps")`, or `WORDALIGN_DEVICE=mps` in the environment, runs the model on a Mac's GPU. The default is unchanged (CUDA when there is one, else the CPU), because neither the speed nor the word times have been measured on a Mac. A device that is not there is an error. `scripts/ab/align_bench.py` compares the CPU, PyTorch MPS and MLX.

### Fixed
- `make_aligner` runs the model on CUDA when it is available, on the CPU otherwise. On Colab it ran on the CPU and did not finish four one-hour tracks in 3 h.

## [2026.10.19.1] - 2026-10-19

### Added
- The aligner core, moved out of `podcast-magic` (`transcribe/align.py`) into one shared file so
  `colab-transcribe` can upload it to Colab. Behaviour is unchanged; the app's alignment tests
  run through it. New: `refined` (rows to word dicts), `run_jobs` and a command line for Colab.
