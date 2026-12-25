"""Level and envelope helpers for the programme-level passes.

Nothing here knows about files, timelines or hosts: everything takes and
returns float arrays at a given sample rate.  Filtering and band splitting are
deliberately absent -- ``chain`` owns those, and a second copy here would give
the package two of each.
"""

import numpy as np

from .errors import NotMono

EPS = 1e-12

#: Silence, in dB. The logarithm of zero is -inf and it spreads into every
#: sum it reaches -- a noise floor, a threshold, a preview bar. Lives here
#: because this is the module that converts to dB; ``rms`` and ``grid`` both
#: read it from here rather than each keeping one.
FLOOR_DB = -120.0


def as_mono(audio, name="track", dtype=np.float64):
    """Return ``audio`` as a 1-D float64 array, refusing anything multi-channel.

    A microphone is always mono out.  Two channels break the arithmetic in
    three places silently (de-bleeding reads only the first channel, the
    programme ceiling broadcasts stems of differing channel counts, and panning
    is a mono-source idea), so this refuses rather than picking a channel.
    """
    arr = np.asarray(audio)
    if arr.ndim == 2 and arr.shape[1] == 1:
        arr = arr[:, 0]
    if arr.ndim != 1:
        raise NotMono(
            f"{name}: expected a mono microphone track, got shape {arr.shape}"
        )
    # dtype=None keeps the caller's dtype: a float32 stem stays float32
    # instead of materialising a float64 copy of the whole track.
    return arr if dtype is None else arr.astype(dtype, copy=False)


def lin_to_db(lin):
    return 20.0 * np.log10(np.maximum(np.asarray(lin, dtype=np.float64), EPS))


def moving_rms(audio, window_samples):
    """RMS over a centred rectangular window, vectorised.

    Used as the level detector in front of every dynamics stage.  The window
    length *is* the attack time: it must be longer than a pitch period or the
    gain follows the waveform instead of the level, which is harmonic
    distortion by definition (see ``dynamics.PEAK_ATTACK_MS``).
    """
    from scipy.ndimage import uniform_filter1d

    window_samples = max(1, int(window_samples))
    squared = np.asarray(audio, dtype=np.float64) ** 2
    mean_square = uniform_filter1d(squared, size=window_samples, mode="nearest")
    # The accumulator can land a hair below zero on near-silence; sqrt of that is
    # a NaN that then spreads through every dB conversion downstream.
    return np.sqrt(np.maximum(mean_square, 0.0))
