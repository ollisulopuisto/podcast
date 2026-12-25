"""``podcast-magic --selftest-engines``: does the packaged app have its engines?

A module missing from the package shows up only when someone starts a
transcription, and the interface then says the engine is not installed. This
runs each engine as far as it goes without a model: nothing is downloaded.
"""

from __future__ import annotations

import sys
from collections.abc import Callable


def _whisper_mlx() -> None:
    import mlx.core as mx

    # The Metal library is a data file of its own; without it the first
    # computation fails, not the import.
    if float((mx.ones((8, 8)) @ mx.ones((8, 8))).sum()) != 512.0:
        raise RuntimeError("wrong result from Metal")
    import mlx_whisper.timing
    import numpy as np
    from mlx_whisper.audio import log_mel_spectrogram
    from mlx_whisper.tokenizer import get_tokenizer

    from .transcribe.backends.mlx import one_openmp

    one_openmp()
    log_mel_spectrogram(np.zeros(16000, dtype=np.float32))
    get_tokenizer(multilingual=True).encode("koe")
    # Word times go through numba, whose threads must live with torch's.
    mlx_whisper.timing.dtw(np.random.default_rng(0).random((4, 6)))


def _whisper_ct2() -> None:
    import ctranslate2
    import numpy as np
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    ctranslate2.get_supported_compute_types("cpu")
    # The speech detector is an ONNX file inside the package.
    get_speech_timestamps(np.zeros(16000, dtype=np.float32), VadOptions())


def _aligner() -> None:
    import torch
    import torchaudio

    torchaudio.pipelines.MMS_FA.get_tokenizer()
    scores = torch.zeros(1, 40, 20).log_softmax(-1)
    path, _ = torchaudio.functional.forced_align(
        scores, torch.tensor([[3, 4, 5]], dtype=torch.int32), blank=0
    )
    if path.shape != (1, 40):
        raise RuntimeError("wrong result from the aligner")


def _orukeet() -> None:
    import orukeet
    import orukeet.audio
    import orukeet.worker  # noqa: F401 — the child process runs it


def _ultra() -> None:
    import moondream
    from kestrel.models.registry import get_spec

    from .transcribe.backends.ultra import MODEL

    # Photon finds a model's code by name, so nothing imports it until then.
    if not callable(moondream.photon) or not get_spec(MODEL):
        raise RuntimeError("Photon does not know the model")


def checks(platform: str = sys.platform) -> dict[str, Callable[[], None]]:
    """What this platform's package promises (``scripts/build_app.py``)."""
    everywhere = {"faster-whisper": _whisper_ct2, "word alignment": _aligner}
    if platform != "darwin":
        return everywhere
    return {"mlx-whisper": _whisper_mlx, **everywhere,
            "orukeet": _orukeet, "parakeet-ultra": _ultra}


def engines() -> int:
    failed = 0
    for name, check in checks().items():
        try:
            check()
        except Exception as exc:
            failed += 1
            print(f"selftest-engines: {name}: failed: {type(exc).__name__}: {exc}",
                  file=sys.stderr)
        else:
            print(f"selftest-engines: {name}: ok")
    return 1 if failed else 0
