"""Galleria ja parit: laajan korvike kun laajaa ei ole (2026-12-21).

Etänä tallennettu jakso: kolme tiedostoa, kussakin yksi kasvo ja yksi ääni.
Laajaa ei ole, joten alku, loppu, päällekkäispuhe ja pitkän puheenvuoron
katko jäävät ilman kuvaa. Käyttäjän valinta: kaikki rinnakkain korvaa
laajan, ja kaksi ihmistä rinnakkain näkyy kun he vaihtavat vuoroja
nopeasti tai puhuvat päällekkäin.
"""

import numpy as np

from autoraffkat import gallery
from autoraffkat.decide import Grid, Segment, ShotLanes, SpeakerLanes, decide
from autoraffkat.model import HOP, Globals

SECONDS = 120.0


def _lane(name, spans, n):
    on = np.zeros(n, bool)
    for a, b in spans:
        on[int(a / HOP):int(b / HOP)] = True
    return SpeakerLanes(name, np.where(on, -20.0, -60.0), on, f"cam-{name}")


def _remote(a, b, c, seconds=SECONDS, wide=False):
    n = int(seconds / HOP)
    shots = [ShotLanes(f"cam-{x}", x, (i,)) for i, x in enumerate("ABC")]
    if wide:
        shots.insert(0, ShotLanes("wide", "Wide", (0, 1, 2), context=True))
    return Grid(n, 0.0, speakers=[_lane("A", a, n), _lane("B", b, n), _lane("C", c, n)],
                shots=shots)


# Vuorot: A puhuu pitkään, sitten B, sitten C. Ei päällekkäisyyttä.
TURNS = ([(0, 40)], [(40, 80)], [(80, 120)])


def test_without_a_wide_the_gallery_and_the_pairs_are_added():
    grid = gallery.augment(_remote(*TURNS))
    keys = [s.key for s in grid.shots]
    assert gallery.GALLERY_KEY in keys
    shot = next(s for s in grid.shots if s.key == gallery.GALLERY_KEY)
    assert shot.context and shot.covers == (0, 1, 2)
    pairs = [s for s in grid.shots if s.key.startswith(gallery.PAIR_PREFIX)]
    assert sorted(s.covers for s in pairs) == [(0, 1), (0, 2), (1, 2)]
    assert not any(s.context for s in pairs)


def test_a_real_wide_is_left_alone():
    grid = _remote(*TURNS, wide=True)
    assert gallery.augment(grid) is grid


def test_two_people_get_the_gallery_and_no_pairs():
    n = int(SECONDS / HOP)
    grid = Grid(n, 0.0, speakers=[_lane("A", [(0, 60)], n), _lane("B", [(60, 120)], n)],
                shots=[ShotLanes("cam-A", "A", (0,)), ShotLanes("cam-B", "B", (1,))])
    keys = [s.key for s in gallery.augment(grid).shots]
    assert gallery.GALLERY_KEY in keys
    assert not any(k.startswith(gallery.PAIR_PREFIX) for k in keys)


def test_the_programme_opens_and_closes_on_everyone_side_by_side():
    segments = decide(gallery.augment(_remote(*TURNS)), Globals(wide_every=0)).segments
    first, last = segments[0], segments[-1]
    assert first.gallery == ("A", "B", "C") and last.gallery == ("A", "B", "C")
    # Kuvan kulma on oikea kamera, ei virtuaalinen avain: kaikki viennin
    # jälkeinen koodi lukee raita-avaimia.
    assert all(not s.angle.startswith("@") for s in segments)
    assert first.angle in {"cam-A", "cam-B", "cam-C"}
    middle = [s for s in segments if 5 < s.start < 110]
    assert all(s.gallery == () for s in middle)


def test_crosstalk_shows_the_two_who_talk():
    # B ja C puhuvat päällekkäin 50–58 s.
    grid = gallery.augment(_remote([(0, 40)], [(40, 58)], [(50, 120)]))
    segments = decide(grid, Globals(wide_every=0, overlap_rule="wide")).segments
    at = next(s for s in segments if s.start <= 54 < s.end)
    assert at.gallery == ("B", "C")


def test_a_quick_back_and_forth_is_one_pair_shot():
    # A ja B vaihtavat vuoroa kolmen sekunnin välein 30–60 s.
    a = [(0, 30)] + [(t, t + 3) for t in range(30, 60, 6)]
    b = [(t, t + 3) for t in range(33, 60, 6)]
    grid = gallery.augment(_remote(a, b, [(60, 120)]))
    segments = decide(grid, Globals(wide_every=0, min_shot=1.4)).segments
    at = next(s for s in segments if s.start <= 45 < s.end)
    assert at.gallery == ("A", "B")
    assert at.start <= 34 and at.end >= 57   # L-leikkaus siirtää rajaa
    # Pitkä yksinpuhe ei ole vaihtoa.
    assert next(s for s in segments if s.start <= 15 < s.end).gallery == ()


def test_the_preview_legend_still_names_the_gallery():
    grid = gallery.augment(_remote(*TURNS))
    decision = decide(grid, Globals(wide_every=0))
    index = [s.key for s in grid.shots].index(gallery.GALLERY_KEY)
    assert decision.chosen[int(1 / HOP)] == index


def test_a_long_monologue_breaks_to_the_gallery():
    segments = decide(gallery.augment(_remote(*TURNS)),
                      Globals(wide_every=10, wide_hold=2, min_shot=1)).segments
    inside = [s for s in segments if 5 < s.start < 35]
    assert any(s.gallery == ("A", "B", "C") for s in inside)


def test_resolving_keeps_the_seams_and_labels():
    grid = gallery.augment(_remote(*TURNS))
    segs = [Segment(gallery.GALLERY_KEY, "A & B & C", 0, 5), Segment("cam-A", "A", 5, 40)]
    out = gallery.resolve(segs, grid)
    assert [(s.start, s.end) for s in out] == [(0, 5), (5, 40)]
    assert out[0].gallery == ("A", "B", "C") and out[0].label == "A & B & C"
