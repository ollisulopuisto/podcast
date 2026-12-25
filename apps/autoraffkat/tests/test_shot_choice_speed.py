"""Kuvan valinta jaksoittain: sama tulos kuin suoralla silmukalla, ilman
numpy-kutsua jokaiselle jaksolle.

Säätökierros ajaa päätöksen jokaisesta liukusäätimen liikkeestä. 60 minuutin
kahden puhujan ohjelmassa on 17 000 jaksoa, ja ``np.flatnonzero`` jokaiselle
oli suurin osa odotuksesta.
"""

from __future__ import annotations

from itertools import pairwise

import numpy as np
import pytest

from autoraffkat import decide
from autoraffkat.decide import HOLD, WIDE, Grid, ShotLanes, SpeakerLanes
from autoraffkat.model import Globals


def _grid(seed: int, n: int = 6000, speakers: int = 3) -> Grid:
    """Satunnaista puhetta tavurytmissä ja kuvia joista osa puuttuu paikoin."""
    rng = np.random.default_rng(seed)

    def bursts(low: int, high: int) -> np.ndarray:
        edges = np.cumsum(rng.integers(low, high, n // low + 1))
        return (np.searchsorted(edges, np.arange(n), side="right") % 2).astype(bool)

    people = [
        SpeakerLanes(name, rng.uniform(-40, -10, n).astype(np.float32), bursts(5, 60), None)
        for name in "ABC"[:speakers]
    ]
    shots = [
        ShotLanes("room", "Room", tuple(range(speakers)), context=bool(seed % 2)),
        ShotLanes("a1", "A", (0,), bursts(200, 900)),
        ShotLanes("a2", "A alternate", (0,)),
        ShotLanes("pair", "A & B", (0, 1), bursts(200, 900)),
        ShotLanes("b", "B", (1,)),
    ]
    return Grid(n, 0, speakers=people, shots=shots)


def _reference(candidates: np.ndarray) -> np.ndarray:
    """Valinta sellaisena kuin se on määritelty: nykyinen kuva jos se kelpaa,
    muuten ensimmäinen kelpaava, ja pito kun mikään ei kelpaa."""
    want = np.full(candidates.shape[1], HOLD, dtype=np.int32)
    changes = np.flatnonzero(np.any(candidates[:, 1:] != candidates[:, :-1], axis=0)) + 1
    current = -1
    for low, high in pairwise([0, *changes.tolist(), candidates.shape[1]]):
        options = np.flatnonzero(candidates[:, low])
        if not options.size:
            continue
        if current not in options:
            current = int(options[0])
        want[low:high] = current
    return want


def _candidates(grid: Grid, settings: Globals) -> np.ndarray:
    """Tiukimmat kelpaavat kuvat joka hetkelle, samoista säännöistä laskettuna."""
    active, levels = decide.voices(grid)
    count = active.sum(axis=0)
    loudest = np.where(active, levels, -300.0).argmax(axis=0)
    overlap = decide._open_runs(count >= 2, decide._hops(settings.min_overlap))
    required = active.copy()
    brief = np.flatnonzero((count >= 2) & ~overlap)
    required[:, brief] = False
    required[loudest[brief], brief] = True
    scores = []
    for shot in grid.shots:
        outside = [i for i in range(len(grid.speakers)) if i not in shot.covers]
        shows = (count > 0) & ~required[outside].any(axis=0)
        if shot.available is not None:
            shows &= shot.available
        cost = len(shot.covers) + (len(grid.speakers) + 1 if shot.context else 0)
        scores.append(np.where(shows, cost, 999))
    scores = np.array(scores)
    best = scores.min(axis=0)
    return (scores == best) & (best < 999)


@pytest.mark.parametrize("seed", range(6))
def test_the_choice_matches_the_plain_loop(seed):
    grid = _grid(seed)
    settings = Globals(overlap_rule="wide", min_overlap=0.4)
    expected = _reference(_candidates(grid, settings))
    context = next((i for i, s in enumerate(grid.shots) if s.key == grid.context_key), None)
    expected[expected == context] = WIDE

    got, _ = decide._want_array(grid, settings)

    assert got.dtype == np.int32
    assert len(set(got.tolist())) >= 4, "the material does not exercise the choice"
    np.testing.assert_array_equal(got, expected)


def test_the_choice_makes_no_numpy_call_per_stretch(monkeypatch):
    """Ei aikaraja vaan kutsujen määrä: se on sama joka koneella."""
    calls = []
    original = np.flatnonzero
    monkeypatch.setattr(np, "flatnonzero", lambda a: calls.append(1) or original(a))
    decide._want_array(_grid(1, n=20_000), Globals(overlap_rule="wide"))
    assert len(calls) < 20, f"{len(calls)} calls for one decision"
