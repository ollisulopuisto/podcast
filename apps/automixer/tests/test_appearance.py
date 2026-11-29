"""Portable appearance helpers: waveform identity and log-strip geometry."""
from automixer.appearance import (
    BAR_COUNT,
    LOG_HEIGHT,
    bar_rects,
    resize_for_log,
    waveform_bars,
)


def test_waveform_is_never_flat_and_stays_in_range():
    for count in (1, 5, BAR_COUNT, 40):
        bars = waveform_bars(count)
        assert len(bars) == count
        assert all(0 < h <= 1 for h in bars)
    assert max(waveform_bars()) == 1.0


def test_bar_rects_fit_the_box_and_are_centred():
    rects = bar_rects(300, 70)
    assert len(rects) == BAR_COUNT
    for x, y, w, h in rects:
        assert 0 <= x and x + w <= 300
        assert 0 <= y and y + h <= 70
        assert abs((y + h / 2) - 35) < 1e-9
    assert bar_rects(0, 10) == []


def test_log_strip_keeps_the_top_edge_fixed():
    frame = (100, 200, 920, 650)
    grown = resize_for_log(frame, True)
    assert grown == (100, 200 - LOG_HEIGHT, 920, 650 + LOG_HEIGHT)
    assert grown[1] + grown[3] == frame[1] + frame[3]
    assert resize_for_log(grown, False) == frame
