"""Puhujien tunnistus pyannote.audio 4:llä, ilman mallia ja verkkoa."""

from __future__ import annotations

import inspect
from types import SimpleNamespace

from fcp_subs_whisper import main


def test_pyannote_does_not_report_the_recording():
    """pyannote 4 lähettää oletuksena äänitteen keston ja puhujamäärän."""
    from pyannote.audio.telemetry import metrics

    assert metrics.is_metrics_enabled() is False


def test_diarize_speaks_the_installed_pyannotes_language(monkeypatch):
    import pyannote.audio

    signature = inspect.signature(pyannote.audio.Pipeline.from_pretrained)
    seen = {}

    class Annotation:
        def itertracks(self, yield_label):
            assert yield_label
            yield SimpleNamespace(start=0.5, end=2.0), "A", "SPEAKER_00"

    class FakePipeline:
        @staticmethod
        def from_pretrained(*args, **kwargs):
            seen.update(signature.bind(*args, **kwargs).arguments)
            return FakePipeline()

        def to(self, _device):
            return self

        def __call__(self, _path):
            return SimpleNamespace(speaker_diarization=Annotation())

    monkeypatch.setattr(pyannote.audio, "Pipeline", FakePipeline)
    assert main.diarize("a.wav", "tunniste") == [
        {"start": 0.5, "end": 2.0, "speaker": "SPEAKER_00"}
    ]
    assert seen["token"] == "tunniste"
