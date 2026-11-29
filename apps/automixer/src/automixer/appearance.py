"""Portable pieces of the Automixer look: the waveform identity and sizes.

The AppKit shell draws these with system colours only, so light and dark
mode follow the Mac. No colour constants live here on purpose.
"""
from __future__ import annotations

import math

BAR_COUNT = 21
# A speech-like envelope: quiet edges, a few louder syllables in the middle.
_SHAPE = (.18, .3, .46, .38, .62, .8, .55, .9, .7, 1.0, .74, .92,
          .6, .82, .5, .66, .4, .48, .3, .24, .16)


def waveform_bars(count=BAR_COUNT):
    """Bar heights in 0..1, symmetric-looking and never flat. Same shape for
    the drop target and the app icon, so the two read as one identity."""
    if count < 1:
        return []
    if count == len(_SHAPE):
        return list(_SHAPE)
    out = []
    for i in range(count):
        pos = i / max(count - 1, 1) * (len(_SHAPE) - 1)
        lo = int(math.floor(pos))
        hi = min(lo + 1, len(_SHAPE) - 1)
        out.append(_SHAPE[lo] + (_SHAPE[hi] - _SHAPE[lo]) * (pos - lo))
    return out


def bar_rects(width, height, count=BAR_COUNT, gap_ratio=.55, min_height=.08):
    """(x, y, w, h) per bar, vertically centred in a width x height box."""
    heights = waveform_bars(count)
    if not heights or width <= 0 or height <= 0:
        return []
    slot = width / count
    bar = slot / (1 + gap_ratio)
    rects = []
    for i, h in enumerate(heights):
        h = max(h, min_height) * height
        rects.append((i * slot + (slot - bar) / 2, (height - h) / 2, bar, h))
    return rects


LOG_HEIGHT = 200


def resize_for_log(frame, shown, log_height=LOG_HEIGHT):
    """Frame (x, y, w, h) after showing or hiding the log strip. The strip is
    added at the bottom and the top edge stays put, so controls do not jump.
    Call only when the visibility actually changes."""
    x, y, w, h = frame
    delta = log_height if shown else -log_height
    return (x, y - delta, w, h + delta)
