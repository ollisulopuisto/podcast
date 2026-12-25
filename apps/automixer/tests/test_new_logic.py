import mlx.core as mx
import numpy as np
import pytest
import soundfile as sf

from automixer.domain.processor import GainProcessor
from automixer.domain.track import Track


def test_gain_processor():
    signal = mx.ones((100, 1))
    gain = GainProcessor(gain_db=6.0)  # ~2x
    processed = gain.process(signal, 100)
    assert processed[0, 0].item() == pytest.approx(2.0, rel=1e-2)


def test_track_loudness_analysis(tmp_path):
    # Create a mock wav file
    sr = 44100
    duration = 2
    # Sine wave at 0.1 peak
    t = np.linspace(0, duration, sr * duration)
    data = 0.1 * np.sin(2 * np.pi * 440 * t)

    wav_path = tmp_path / "test.wav"
    sf.write(wav_path, data, sr)

    track = Track("test", str(wav_path))
    track.load()

    assert track.loudness is not None
    # A sine wave at 0.1 peak is roughly -23 LUFS
    assert -30 < track.loudness < -10


def test_track_loudness_uses_the_shared_meter(tmp_path):
    from speechmix.meter import Meter

    rng = np.random.default_rng(6)
    audio = (0.1 * rng.standard_normal(48000 * 5)).astype(np.float32)
    path = tmp_path / "t.wav"
    sf.write(path, audio, 48000, subtype="FLOAT")
    track = Track("t", str(path))
    track.read()
    assert abs(track.loudness - Meter(48000).integrated_loudness(audio)) < 1e-6
