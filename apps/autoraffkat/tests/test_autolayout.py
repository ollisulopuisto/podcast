"""Automaattinen asettelu: kuvien kestoista jaksot, ei välkettä."""

from __future__ import annotations

import pytest

from autoraffkat import autolayout
from autoraffkat.layout import LAYOUT_SINGLE, LAYOUT_WIDE_TOP


@pytest.fixture(autouse=True)
def _numbers(monkeypatch):
    """Testit käyttävät omia luvuilla jotta ne eivät kaadu kun makuarvoja
    säädetään: pito 10 s, jakso vähintään 20 s."""
    monkeypatch.setattr(autolayout, "HOLD", 10.0)
    monkeypatch.setattr(autolayout, "MIN_RUN", 20.0)


def test_a_long_hold_is_one_picture_and_quick_exchange_is_the_wide_on_top():
    durations = [4.0, 5.0, 4.0, 6.0, 5.0, 30.0]    # vuorottelu 24 s, sitten pito
    assert autolayout.plan(durations) == [LAYOUT_WIDE_TOP] * 5 + [LAYOUT_SINGLE]


def test_a_short_run_takes_the_layout_of_its_longer_neighbour():
    """Kahden sekunnin pito kesken vuorottelun ei vaihda asettelua, eikä
    lyhyt vuorottelu pitkän pidon sisällä: se olisi välke."""
    inside_exchange = [5.0] * 6 + [12.0] + [5.0] * 6       # yksi 12 s pito
    assert set(autolayout.plan(inside_exchange)) == {LAYOUT_WIDE_TOP}
    inside_hold = [30.0, 5.0, 4.0, 30.0]                   # 9 s vuorottelua
    assert set(autolayout.plan(inside_hold)) == {LAYOUT_SINGLE}


def test_both_long_runs_are_kept_and_the_boundary_is_at_a_shot_edge():
    durations = [5.0] * 5 + [25.0] + [5.0] * 5             # 25 s, 25 s, 25 s
    plan = autolayout.plan(durations)
    assert plan == [LAYOUT_WIDE_TOP] * 5 + [LAYOUT_SINGLE] + [LAYOUT_WIDE_TOP] * 5


def test_nothing_in_nothing_out():
    assert autolayout.plan([]) == []
    assert autolayout.plan([3.0]) == [LAYOUT_WIDE_TOP]     # yksin jäävä lyhyt kuva


def test_the_plan_is_deterministic_and_has_one_entry_per_shot():
    durations = [2.0, 15.0, 3.0, 40.0, 4.0, 4.0, 9.0, 11.0]
    assert autolayout.plan(durations) == autolayout.plan(list(durations))
    assert len(autolayout.plan(durations)) == len(durations)


def test_the_boundaries_are_where_the_layout_changes():
    plan = [LAYOUT_WIDE_TOP] * 3 + [LAYOUT_SINGLE] * 2 + [LAYOUT_WIDE_TOP]
    assert autolayout.changes(plan) == [3, 5]


# --- laaja lähikuvan parina (2026-12-20) -------------------------------------
# Käyttäjä: pystysiivu laajasta on kömpelö, kun ihmiset eivät katso kameraan.
# Oletuksena laaja näytetään vain kokonaisena ylhäällä, ja alla on puhujan
# lähikuva; jos omaa ei ole, jaettu kamera rajattuna puhujaan.


def _pair_roles():
    from types import SimpleNamespace as NS

    return NS(wide_key="W", shots=[
        NS(key="W", covers=["A", "B", "C"], context=True),
        NS(key="CAM_C", covers=["C"], context=False),
        NS(key="CAM_AB", covers=["A", "B"], context=False),
    ])


def test_a_wide_becomes_the_speakers_close_up_under_the_wide():
    from autoraffkat.model import Segment

    out = autolayout.pair_wides([
        Segment("CAM_C", "C", 0.0, 5.0),
        Segment("W", "Laaja", 5.0, 9.0, focus="C"),
        Segment("W", "Laaja", 9.0, 12.0, focus="A"),
        Segment("CAM_AB", "A", 12.0, 20.0),
    ], _pair_roles())
    assert [(s.angle, s.focus, s.paired) for s in out] == [
        ("CAM_C", "", False),
        ("CAM_C", "C", True),        # oma lähikuva
        ("CAM_AB", "A", True),       # jaettu kamera, rajataan puhujaan
        ("CAM_AB", "", False),
    ]
    assert [(s.start, s.end) for s in out] == [(0, 5), (5, 9), (9, 12), (12, 20)]


def test_a_wide_with_nobody_to_show_stays_a_wide():
    from autoraffkat.model import Segment

    out = autolayout.pair_wides([Segment("W", "Laaja", 0.0, 4.0)], _pair_roles())
    assert [(s.angle, s.paired) for s in out] == [("W", False)]


def test_a_silent_wide_keeps_the_last_speaker_or_takes_the_next():
    """Hiljaisuus tai päällekkäispuhe: alla pysyy viimeisin yksin puhunut;
    avauslaajassa ennen ketään seuraava puhuja."""
    from autoraffkat.model import Segment

    out = autolayout.pair_wides([
        Segment("W", "Laaja", 0.0, 2.0),
        Segment("CAM_C", "C", 2.0, 8.0),
        Segment("W", "Laaja", 8.0, 10.0),
    ], _pair_roles())
    assert [(s.angle, s.focus, s.paired) for s in out] == [
        ("CAM_C", "C", True), ("CAM_C", "", False), ("CAM_C", "C", True)]


def test_the_pair_is_the_default_vertical_layout():
    from autoraffkat.layout import LAYOUT_PAIR, LAYOUTS
    from autoraffkat.model import Globals

    assert LAYOUT_PAIR in LAYOUTS
    assert Globals().vertical_layout == LAYOUT_PAIR
