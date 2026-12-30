"""Leikkaussääntöjen hallitsija: järjestys, tahdinapaisu ja leikkausten syyt."""

from dataclasses import replace

import pytest

from autoraffkat import cutrules
from autoraffkat.cutrules import (
    BEAT,
    CUT_ON_ACTION,
    DIALOGUE,
    LONG_TAKE,
    MANUAL,
    MIN_SHOT,
    PROGRAMME,
    REACTION,
    RULES,
    SOURCE_EDIT,
    VOICE,
    BeatGrid,
    counts,
    snap,
)
from autoraffkat.model import Segment


def segments(*rules, length=2.0):
    """Peräkkäisiä kuvia annetuilla syillä, kukin ``length`` sekuntia."""
    out = []
    for index, rule in enumerate(rules):
        start = index * length
        out.append(Segment(f"c{index}", f"C{index}", start, start + length, rule=rule))
    return out


def boundary(at: float, rule: str) -> list[Segment]:
    """Kaksi kuvaa joiden raja on ``at``: leikkaus jonka syy on ``rule``."""
    return [
        Segment("a", "A", 0.0, at, rule=PROGRAMME),
        Segment("b", "B", at, at + 4.0, rule=rule),
    ]


def test_the_precedence_is_one_ordered_list():
    """Järjestys on yksi lista: arvot juoksevat nollasta, avaimet ovat uniikkeja."""
    assert [rule.rank for rule in RULES] == list(range(len(RULES)))
    assert len({rule.key for rule in RULES}) == len(RULES)
    assert cutrules.RANK == {rule.key: rule.rank for rule in RULES}


def test_the_beat_is_the_only_bias_and_it_is_last():
    """Vinouma ei sijoita mitään, ja siksi se on heikoin sääntö."""
    assert [rule.key for rule in RULES if rule.kind == cutrules.BIAS] == [BEAT]
    assert RULES[-1].key == BEAT


def test_every_rule_that_carries_meaning_outranks_every_clock_rule():
    """Merkitys ennen kelloa: se on koko hallitsijan idea."""
    meaning = [rule.rank for rule in RULES if rule.carries_meaning]
    clock = [rule.rank for rule in RULES if not rule.carries_meaning]
    assert max(meaning) < min(clock)


def test_an_unknown_rule_carries_no_meaning():
    """Ilman sääntöä ei ole perustetta, ja tuntematonta paikkaa ei siirretä."""
    assert not cutrules.carries_meaning("")
    assert not cutrules.carries_meaning("keksitty")
    assert not cutrules.snap_candidate("")
    assert not cutrules.snap_candidate(BEAT)


def test_the_beat_grid_follows_the_tempo():
    """Isku on 60/tempo sekuntia, ja ensimmäinen isku siirtää koko ruudukkoa."""
    grid = BeatGrid(bpm=120.0, first_beat=0.2)
    assert grid.period == pytest.approx(0.5)
    assert grid.window_seconds == pytest.approx(0.25)
    assert grid.nearest(1.0) == pytest.approx(1.2)
    assert grid.nearest(0.9) == pytest.approx(0.7)


def test_a_tempo_outside_the_range_is_refused():
    """Alle 40 ja yli 240 iskun «tahti» on mittausvirhe eikä tahti."""
    with pytest.raises(ValueError):
        BeatGrid(bpm=20.0)
    with pytest.raises(ValueError):
        BeatGrid(bpm=300.0)


def test_an_unmotivated_cut_snaps_to_the_nearest_beat():
    """Kellon sijoittama leikkaus siirtyy iskulle ja kertoo sen syykseen."""
    out = snap(boundary(2.08, MIN_SHOT), BeatGrid(bpm=120.0), min_shot=1.0)
    assert out[0].end == pytest.approx(2.0)
    assert out[1].start == pytest.approx(2.0)
    assert out[1].rule == BEAT


def test_a_long_take_break_snaps_too():
    """Pitkän puheenvuoron katkaisu on kellon sijoittama, joten se siistitään."""
    out = snap(boundary(2.08, LONG_TAKE), BeatGrid(bpm=120.0), min_shot=1.0)
    assert out[1].start == pytest.approx(2.0)
    assert out[1].rule == BEAT


@pytest.mark.parametrize(
    "rule", [PROGRAMME, MANUAL, SOURCE_EDIT, CUT_ON_ACTION, DIALOGUE, VOICE, REACTION]
)
def test_a_motivated_cut_is_never_moved(rule):
    """Merkitystä kantava leikkaus ei siirry tahdin takia."""
    out = snap(boundary(2.08, rule), BeatGrid(bpm=120.0), min_shot=1.0)
    assert out[1].start == pytest.approx(2.08)
    assert out[1].rule == rule


def test_a_cut_outside_the_window_stays_where_it_is():
    """Ikkuna on iskuina: puoli iskua on oletus, ja pienempi ikkuna jättää kauas."""
    out = snap(boundary(2.2, MIN_SHOT), BeatGrid(bpm=120.0, window=0.25), min_shot=1.0)
    assert out[1].start == pytest.approx(2.2)
    assert out[1].rule == MIN_SHOT


def test_the_minimum_shot_survives_the_snap():
    """Vähimmäiskesto on lujin lupaus, eikä tahti saa rikkoa sitä."""
    segments_in = [
        Segment("a", "A", 0.0, 2.1, rule=PROGRAMME),
        Segment("b", "B", 2.1, 3.2, rule=MIN_SHOT),
    ]
    out = snap(segments_in, BeatGrid(bpm=120.0), min_shot=2.0)
    assert out[1].start == pytest.approx(2.1)


def test_snapping_twice_changes_nothing():
    """Jo tahdilla oleva leikkaus ei siirry uudestaan."""
    grid = BeatGrid(bpm=120.0)
    once = snap(boundary(2.08, MIN_SHOT), grid, min_shot=1.0)
    assert snap(once, grid, min_shot=1.0) == once


def test_an_unattributed_cut_is_left_alone():
    """Ilman syytä ei siirretä: siirretty leikkaus on muutos jonka näkee."""
    out = snap(boundary(2.08, ""), BeatGrid(bpm=120.0), min_shot=1.0)
    assert out[1].start == pytest.approx(2.08)


def test_the_programme_start_is_never_moved():
    """Ensimmäinen raja on ohjelman alku eikä leikkaus."""
    segments_in = segments(PROGRAMME, MIN_SHOT)
    segments_in[0] = replace(segments_in[0], start=0.06, end=2.06)
    segments_in[1] = replace(segments_in[1], start=2.06, end=4.0)
    out = snap(segments_in, BeatGrid(bpm=120.0), min_shot=1.0)
    assert out[0].start == pytest.approx(0.06)


def test_counts_follow_the_precedence_order():
    """Yhteenveto kertoo montako leikkausta kukin sääntö sijoitti."""
    tally = counts(segments(PROGRAMME, MIN_SHOT, DIALOGUE, MIN_SHOT, BEAT))
    assert tally == {DIALOGUE: 1, MIN_SHOT: 2, BEAT: 1}
    assert list(tally) == [DIALOGUE, MIN_SHOT, BEAT]
