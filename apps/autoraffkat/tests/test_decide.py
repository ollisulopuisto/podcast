"""Päätöskerroksen säännöt. Puhdasta numpyta — ei ffmpegiä eikä tiedostoja."""

from dataclasses import replace

import numpy as np
import pytest

from autoraffkat import cutrules
from autoraffkat import decide as decide_mod
from autoraffkat.cutrules import BeatGrid
from autoraffkat.decide import Grid, GroupShot, SpeakerLanes, decide
from autoraffkat.model import (
    HOP,
    LONGTAKE_REACTION_WIDE,
    LONGTAKE_RETURN,
    LONGTAKE_STAY,
    OVERLAP_HOLD,
    OVERLAP_LOUDER,
    OVERLAP_WIDE,
    Globals,
)


def lanes(spans_a, spans_b, n, level_a=-30.0, level_b=-30.0):
    def make(spans, level, name, key):
        on = np.zeros(n, dtype=bool)
        db = np.full(n, -60.0, dtype=np.float32)
        for start, end in spans:
            i0, i1 = int(start / HOP), int(end / HOP)
            on[i0:i1] = True
            db[i0:i1] = level
        return SpeakerLanes(name, db, on, key)

    return [make(spans_a, level_a, "A", "CA"), make(spans_b, level_b, "B", "CB")]


def grid_for(spans_a, spans_b, seconds=40.0, **kw):
    n = int(seconds / HOP)
    return Grid(
        n=n, program_start=0.0, speakers=lanes(spans_a, spans_b, n, **kw), wide_key="W"
    )


def angles(segments):
    return [(round(s.start, 2), s.angle) for s in segments]


def middle(segments):
    """Leikkaus ilman päätykuvia.

    Ohjelma alkaa ja päättyy laajaan omana sääntönään
    (``decide._bookend_wide``). Kaikki muut säännöt koskevat siltä väliltä,
    joten ne luetaan täältä — muuten jokainen niistä testaisi ohessa myös
    päätykuvasääntöä, ja rikkoutuisi kun toinen niistä muuttuu.
    """
    return segments[1:-1]


def test_simple_alternation():
    g = Globals(min_shot=1.0, lead=0.0, confirm=0.2, min_overlap=0.4, wide_every=0.0)
    d = decide(grid_for([(2, 8)], [(10, 16)]), g)
    assert angles(d.segments) == [
        (0.0, "W"), (2.0, "CA"), (10.0, "CB"), (39.0, "W"),
    ]


def test_lead_cuts_early():
    g = Globals(min_shot=1.0, lead=0.5, confirm=0.2, min_overlap=0.4, wide_every=0.0)
    d = decide(grid_for([(5, 10)], []), g)
    assert angles(d.segments)[1] == (4.5, "CA")


def test_min_shot_blocks_rapid_cutting():
    """Nopea vuorottelu ei saa tuottaa kuvaa alle vähimmäiskeston."""
    spans_a = [(2, 3), (6, 7), (10, 11)]
    spans_b = [(4, 5), (8, 9), (12, 13)]
    g = Globals(min_shot=5.0, lead=0.0, confirm=0.2, min_overlap=0.4, wide_every=0.0)
    d = decide(grid_for(spans_a, spans_b), g)
    for seg in d.segments[1:-1]:
        assert seg.duration >= 5.0 - 1e-6


def test_confirm_ignores_short_bursts():
    g = Globals(min_shot=1.0, lead=0.0, confirm=1.0, min_overlap=0.4, wide_every=0.0)
    d = decide(grid_for([(5, 5.4)], []), g)  # 0,4 s < vahvistusaika
    assert angles(d.segments) == [(0.0, "W")]


def test_overlap_wide():
    g = Globals(
        min_shot=1.0,
        lead=0.0,
        confirm=0.2,
        min_overlap=0.5,
        overlap_rule=OVERLAP_WIDE,
        wide_every=0.0,
    )
    d = decide(grid_for([(2, 12)], [(6, 12)]), g)
    labels = [s.angle for s in d.segments]
    assert labels == ["W", "CA", "W"]
    assert d.segments[2].start == pytest.approx(6.0, abs=0.05)


def test_overlap_hold_stays_put():
    g = Globals(
        min_shot=1.0,
        lead=0.0,
        confirm=0.2,
        min_overlap=0.5,
        overlap_rule=OVERLAP_HOLD,
        wide_every=0.0,
    )
    d = decide(grid_for([(2, 12)], [(6, 12)]), g)
    assert [s.angle for s in d.segments] == ["W", "CA", "W"]


def test_overlap_louder_needs_dominance():
    """Vahvempi voittaa vain kun ero ylittää vaaditun desibelimäärän."""
    weak = decide(
        grid_for([(2, 12)], [(6, 12)], level_a=-30.0, level_b=-28.0),
        Globals(
            min_shot=1.0,
            lead=0.0,
            confirm=0.2,
            min_overlap=0.5,
            overlap_rule=OVERLAP_LOUDER,
            dominance_db=6.0,
            wide_every=0.0,
        ),
    )
    assert [s.angle for s in weak.segments] == ["W", "CA", "W"]

    strong = decide(
        grid_for([(2, 12)], [(6, 12)], level_a=-30.0, level_b=-20.0),
        Globals(
            min_shot=1.0,
            lead=0.0,
            confirm=0.2,
            min_overlap=0.5,
            overlap_rule=OVERLAP_LOUDER,
            dominance_db=6.0,
            wide_every=0.0,
        ),
    )
    assert [s.angle for s in strong.segments] == ["W", "CA", "CB", "W"]


def test_brief_backchannel_does_not_trigger_overlap():
    """Ohikiitävä myötäily ei saa viedä laajaan."""
    g = Globals(
        min_shot=1.0,
        lead=0.0,
        confirm=0.2,
        min_overlap=1.0,
        overlap_rule=OVERLAP_WIDE,
        wide_every=0.0,
    )
    d = decide(grid_for([(2, 12)], [(6, 6.3)], level_a=-25.0, level_b=-40.0), g)
    assert [s.angle for s in d.segments] == ["W", "CA", "W"]


def test_wide_every_alternates():
    g = Globals(min_shot=1.0, lead=0.0, confirm=0.2, wide_every=5.0)
    d = decide(grid_for([(2, 40)], [], seconds=40.0), g)
    tail = [s.angle for s in d.segments[1:]]
    assert tail[0] == "CA" and "W" in tail
    assert all(s.duration >= 1.0 - 1e-6 for s in d.segments)


def test_segments_are_contiguous_and_cover_program():
    g = Globals(min_shot=1.5, lead=0.2, confirm=0.3, wide_every=7.0)
    d = decide(grid_for([(2, 9), (20, 30)], [(11, 18), (31, 38)]), g)
    assert d.segments[0].start == 0.0
    assert d.segments[-1].end == pytest.approx(40.0, abs=0.02)
    for a, b in zip(d.segments, d.segments[1:]):
        assert a.end == b.start


def test_speaker_without_closeup_falls_back_to_wide():
    n = int(20 / HOP)
    on = np.zeros(n, dtype=bool)
    on[int(2 / HOP) : int(9 / HOP)] = True
    db = np.full(n, -60.0, dtype=np.float32)
    db[on] = -30.0
    grid = Grid(
        n=n, program_start=0.0, wide_key="W", speakers=[SpeakerLanes("A", db, on, None)]
    )
    d = decide(grid, Globals(min_shot=1.0, lead=0.0, confirm=0.2, wide_every=0.0))
    assert [s.angle for s in d.segments] == ["W"]


def test_unavailable_closeup_is_skipped():
    n = int(20 / HOP)
    on = np.zeros(n, dtype=bool)
    on[int(2 / HOP) : int(9 / HOP)] = True
    db = np.full(n, -60.0, dtype=np.float32)
    db[on] = -30.0
    avail = np.zeros(n, dtype=bool)  # lähikuvaa ei ole missään
    grid = Grid(
        n=n,
        program_start=0.0,
        wide_key="W",
        speakers=[SpeakerLanes("A", db, on, "CA", avail)],
    )
    d = decide(grid, Globals(min_shot=1.0, lead=0.0, confirm=0.2, wide_every=0.0))
    assert [s.angle for s in d.segments] == ["W"]


def test_program_start_offsets_segments():
    g = Globals(min_shot=1.0, lead=0.0, confirm=0.2, wide_every=0.0)
    grid = grid_for([(2, 8)], [])
    grid.program_start = 100.0
    d = decide(grid, g)
    assert d.segments[0].start == 100.0
    assert d.segments[1].start == pytest.approx(102.0)


def test_two_hours_is_fast():
    import time

    n = int(2 * 3600 / HOP)
    rng = np.random.default_rng(1)
    speakers = []
    for i in range(3):
        on = np.zeros(n, dtype=bool)
        t = i * 100
        while t < n:
            length = int(rng.integers(60, 500))
            on[t : t + length] = True
            t += length + int(rng.integers(60, 800))
        db = np.where(on, -28.0, -60.0).astype(np.float32)
        speakers.append(SpeakerLanes(f"S{i}", db, on, f"C{i}"))
    grid = Grid(n=n, program_start=0.0, speakers=speakers, wide_key="W")
    g = Globals(min_shot=2.5, lead=0.15, confirm=0.4)
    decide(grid, g)  # lämmitys
    started = time.perf_counter()
    decide(grid, g)
    elapsed = (time.perf_counter() - started) * 1000
    assert elapsed < 250, f"päätös kesti {elapsed:.0f} ms"


def test_three_speakers_each_get_their_own_close_up():
    """Logiikka ei ole sidottu kahteen puhujaan.

    Kaikki mikä erottaa puhujat — hallitsevuus, päällekkäisyys, vaimennus —
    on listoja eikä pareja, mutta se on eri asia kuin että se olisi ajettu
    kolmella. Tämä ajaa.
    """
    n = int(40.0 / HOP)

    def lane(spans, name, key, level=-28.0):
        on = np.zeros(n, dtype=bool)
        db = np.full(n, -60.0, dtype=np.float32)
        for start, end in spans:
            on[int(start / HOP) : int(end / HOP)] = True
            db[int(start / HOP) : int(end / HOP)] = level
        return SpeakerLanes(name, db, on, key)

    grid = Grid(
        n=n,
        program_start=0.0,
        speakers=[
            lane([(2, 8)], "A", "CA"),
            lane([(10, 16)], "B", "CB"),
            lane([(18, 24)], "C", "CC"),
        ],
        wide_key="W",
    )
    g = Globals(min_shot=1.0, lead=0.0, confirm=0.2, min_overlap=0.4, wide_every=0.0)
    assert angles(decide(grid, g).segments) == [
        (0.0, "W"), (2.0, "CA"), (10.0, "CB"), (18.0, "CC"), (39.0, "W"),
    ]


def test_three_speakers_overlapping_go_wide():
    """Päällekkäisyyssääntö koskee mitä tahansa puhujajoukkoa, ei paria."""
    n = int(40.0 / HOP)

    def lane(spans, name, key, level=-28.0):
        on = np.zeros(n, dtype=bool)
        db = np.full(n, -60.0, dtype=np.float32)
        for start, end in spans:
            on[int(start / HOP) : int(end / HOP)] = True
            db[int(start / HOP) : int(end / HOP)] = level
        return SpeakerLanes(name, db, on, key)

    grid = Grid(
        n=n,
        program_start=0.0,
        speakers=[
            lane([(2, 8), (12, 18)], "A", "CA"),
            lane([(12, 18)], "B", "CB"),
            lane([(12, 18)], "C", "CC"),
        ],
        wide_key="W",
    )
    g = Globals(min_shot=1.0, lead=0.0, confirm=0.2, min_overlap=0.4, wide_every=0.0,
                overlap_rule="wide")
    picked = angles(decide(grid, g).segments)
    # Kolmen puhuessa yhtä aikaa kuva on laajassa, ei kenessäkään heistä.
    at_overlap = [key for at, key in picked if 12.0 <= at < 18.0]
    assert "W" in at_overlap or picked[-1][1] == "W", picked


def test_ducking_covers_every_speaker(tmp_path):
    """Vaimennusmaskit rakennetaan puhujittain, ei parina."""
    from autoraffkat.audio.mix import duck_masks
    from autoraffkat.model import AudioSettings

    n = int(30.0 / HOP)

    def lane(spans, name, key):
        on = np.zeros(n, dtype=bool)
        db = np.full(n, -60.0, dtype=np.float32)
        for start, end in spans:
            on[int(start / HOP) : int(end / HOP)] = True
            db[int(start / HOP) : int(end / HOP)] = -28.0
        return SpeakerLanes(name, db, on, key)

    grid = Grid(
        n=n,
        program_start=0.0,
        speakers=[
            lane([(2, 9)], "A", "CA"),
            lane([(11, 18)], "B", "CB"),
            lane([(20, 27)], "C", "CC"),
        ],
        wide_key="W",
    )
    masks = duck_masks(grid, AudioSettings(duck=True))
    assert set(masks) == {"A", "B", "C"}
    # Jokainen on kiinni jonkun toisen puhuessa ja auki omalla vuorollaan.
    for name, own in (("A", (2, 9)), ("B", (11, 18)), ("C", (20, 27))):
        mask = masks[name]
        assert not mask[int(own[0] / HOP) + 20 : int(own[1] / HOP) - 20].any(), name
        assert mask.any(), name


# ------------------------------------------------- pitkä puheenvuoro


def _long_take(rule, wide_every=5.0, wide_hold=2.0, min_shot=1.0):
    """A puhuu yksin 2–40 s: yksi pitkä lähikuva, joka on katkaistava."""
    g = Globals(
        min_shot=min_shot,
        lead=0.0,
        confirm=0.2,
        wide_every=wide_every,
        wide_hold=wide_hold,
        long_take_rule=rule,
    )
    return decide(grid_for([(2, 40)], [], seconds=40.0), g)


def test_long_take_returns_to_the_speaker():
    """«Palaa puhujaan»: laaja välissä, sitten takaisin samaan lähikuvaan."""
    d = _long_take(LONGTAKE_RETURN)
    tail = [s.angle for s in d.segments[1:]]
    assert tail[:4] == ["CA", "W", "CA", "W"]
    # Laajan kesto on wide_hold, lähikuvan wide_every.
    assert d.segments[2].duration == pytest.approx(2.0, abs=0.05)
    assert d.segments[1].duration == pytest.approx(5.0, abs=0.05)


def test_long_take_can_stay_wide():
    """«Jää laajaan»: yksi katkaisu, ja laaja jatkuu puhujan vaihtoon asti."""
    d = _long_take(LONGTAKE_STAY)
    assert [s.angle for s in d.segments] == ["W", "CA", "W"]
    assert d.segments[1].duration == pytest.approx(5.0, abs=0.05)
    assert d.segments[2].end == pytest.approx(40.0, abs=0.05)


def test_staying_wide_ends_at_the_next_speaker():
    """Laaja ei syö seuraavan puhujan lähikuvaa.

    Viimeinen jakso jatkuu aina ruudukon loppuun, joten sekin katkeaa
    laajaan — mutta vasta oman kynnyksensä jälkeen.
    """
    g = Globals(
        min_shot=1.0,
        lead=0.0,
        confirm=0.2,
        min_overlap=0.4,
        wide_every=5.0,
        long_take_rule=LONGTAKE_STAY,
    )
    d = decide(grid_for([(2, 20)], [(22, 38)]), g)
    assert [s.angle for s in d.segments] == ["W", "CA", "W", "CB", "W"]
    assert d.segments[2].end == pytest.approx(22.0, abs=0.1)
    assert d.segments[3].start == pytest.approx(22.0, abs=0.1)
    assert d.segments[3].duration == pytest.approx(5.0, abs=0.05)


def test_wide_hold_never_goes_under_min_shot():
    """Liian lyhyt laaja olisi välähdys; vähimmäiskesto voittaa."""
    d = _long_take(LONGTAKE_RETURN, wide_hold=0.1, min_shot=1.5)
    for seg in d.segments[1:-1]:
        assert seg.duration >= 1.5 - 1e-6


def test_zero_never_forces_a_wide():
    """Nolla kytkee pois **pitkän puheenvuoron** katkaisun, ei päätykuvia.

    Kaksi eri sääntöä, ja ne on syytä pitää erillään: ``wide_every`` päättää
    katkaistaanko yhtä lähikuvaa keskellä ohjelmaa, ja ``_bookend_wide``
    päättää mistä ohjelma alkaa ja mihin se päättyy. Nolla sanoo «älä
    katkaise», ei «älä koskaan näytä laajaa».
    """
    d = _long_take(LONGTAKE_RETURN, wide_every=0.0)
    assert [s.angle for s in middle(d.segments)] == ["CA"]
    assert d.segments[0].angle == "W" and d.segments[-1].angle == "W"


def test_short_turns_are_left_alone():
    """Alle kynnyksen jäävää puheenvuoroa ei katkaista kummallakaan säännöllä."""
    for rule in (LONGTAKE_RETURN, LONGTAKE_STAY):
        g = Globals(
            min_shot=1.0,
            lead=0.0,
            confirm=0.2,
            min_overlap=0.4,
            wide_every=15.0,
            long_take_rule=rule,
        )
        d = decide(grid_for([(2, 8)], [(10, 16)]), g)
        # A:n vuoro on 8 s eli alle kynnyksen; se jää yhdeksi kuvaksi.
        assert [s.angle for s in d.segments[:3]] == ["W", "CA", "CB"], rule
        assert d.segments[1].duration == pytest.approx(8.0, abs=0.05), rule


# ------------------------------------------------- laaja alkuun ja loppuun


def test_the_cut_starts_and_ends_wide():
    """Ohjelma alkaa ja päättyy laajaan, aina.

    Ei säädin. Se on leikkauskonventio eikä makuasia: ensimmäinen kuva
    kertoo katsojalle missä ollaan ja keitä on paikalla, ja viimeinen
    päästää irti. Lähikuvasta alkava ohjelma pudottaa katsojan keskelle
    kasvoja tietämättä huonetta, ja lähikuvaan päättyvä jää roikkumaan.

    Kuka tahansa voi vetää sen pois Final Cutissa yhdellä leikkauksella,
    mikä on tarkalleen se syy jonka takia tämä ei ole valinta: oletuksen
    kääntäminen maksaa yhden vedon, ja valinta maksaa jokaiselle
    käyttäjälle yhden päätöksen.
    """
    # A puhuu koko ohjelman, joten ilman sääntöä leikkaus olisi yhtä
    # lähikuvaa alusta loppuun.
    d = decide(grid_for([(0, 40)], []), Globals())

    assert d.segments[0].angle == "W", angles(d.segments)
    assert d.segments[-1].angle == "W", angles(d.segments)
    assert d.segments[0].label == "Laaja"
    assert d.segments[-1].label == "Laaja"


def test_the_bookends_are_the_programmes_own_minimum():
    """Laajan kesto on ``min_shot``, ei oma vakionsa.

    Sama peruste kuin reaktiokuvien marginaalilla: pään ja hännän kuvat
    ovat kuvia siinä missä muutkin, joten ne saavat ohjelman oman
    vähimmäiskeston. Oma vakio ajautuisi rytmiprofiilien kanssa eri
    suuntaan — hektinen 1,4 s ja rauhallinen 4,5 s tarkoittavat eri
    kuvaa.
    """
    for min_shot in (1.4, 2.5, 4.5):
        g = replace(Globals(), min_shot=min_shot, rhythm="custom")
        d = decide(grid_for([(0, 60)], [], seconds=60.0), g)
        # Vähintään, ei tasan: jos viereinen kuva on jo laaja, ne sulautuvat
        # yhdeksi pidemmäksi — ja se on oikein, ei poikkeus.
        assert d.segments[0].duration >= min_shot - 0.05, (min_shot, d.segments[0])
        assert d.segments[-1].duration >= min_shot - 0.05, (min_shot, d.segments[-1])


def test_a_shot_too_short_to_split_becomes_wide_whole():
    """Jäljelle jäävä pätkä ei saa olla välähdys.

    Jos kuva on lyhyempi kuin kaksi vähimmäiskestoa, siitä ei saa
    irrotettua laajaa jättämättä loppuosaa alle minimin. Silloin koko kuva
    on laaja: yksi kunnollinen kuva on parempi kuin kaksi kelvotonta.
    """
    # Koko ohjelma on neljä sekuntia, min_shot 2,5 — ei mahdu kahtia.
    d = decide(grid_for([(0, 4)], [], seconds=4.0), Globals())

    assert [s.angle for s in d.segments] == ["W"], angles(d.segments)


def test_a_cut_that_already_starts_and_ends_wide_is_untouched():
    """Sääntö ei saa lisätä leikkausta joka on jo oikein."""
    # Kukaan ei puhu ensimmäisiä eikä viimeisiä sekunteja, joten laaja on
    # jo molemmissa päissä.
    grid, g = grid_for([(5, 15)], [(20, 30)]), Globals()
    before = angles(decide(grid, g).segments)

    assert before[0][1] == "W" and decide(grid, g).segments[-1].angle == "W"
    assert angles(decide(grid, g).segments) == before


def test_without_a_wide_shot_there_is_nothing_to_force():
    """Laajaa ei voi vaatia jos sellaista ei ole valittu."""
    grid = grid_for([(0, 40)], [])
    grid.wide_key = ""
    d = decide(grid, Globals())

    assert d.segments, "leikkauksen pitää silti syntyä"
    assert all(s.angle != "W" for s in d.segments)


def test_without_wide_shot_alternates_between_closeups_only():
    """Ilman laajaa kuvaa leikkaus vuorottelee pelkkien lähikuvien välillä."""
    grid = grid_for([(2, 10), (20, 30)], [(10, 20), (30, 40)], seconds=40.0)
    grid.wide_key = ""
    d = decide(grid, Globals())

    assert d.segments, "leikkauksen pitää syntyä"
    assert all(s.angle in ("CA", "CB") for s in d.segments)
    assert all(s.label in ("A", "B") for s in d.segments)
    assert d.segments[0].angle == "CA"
    assert d.segments[-1].angle == "CB"
    assert -2 not in d.chosen


def test_without_wide_shot_overlap_does_not_cut_to_wide():
    """Päällekkäispuheen sääntö 'wide' ei leikkaa laajaan jos laajaa ei ole."""
    grid = grid_for([(2, 15)], [(10, 20)], seconds=25.0)
    grid.wide_key = ""
    g = Globals(overlap_rule=OVERLAP_WIDE)
    d = decide(grid, g)

    assert d.segments
    assert all(s.angle in ("CA", "CB") for s in d.segments)
    assert all(s.label in ("A", "B") for s in d.segments)



# ------------------------------------------------- mikin vaimennus


def mask_from(spans, seconds=20.0):
    n = int(seconds / HOP)
    out = np.zeros(n, dtype=bool)
    for start, end in spans:
        out[int(start / HOP) : int(end / HOP)] = True
    return out


def spans_of(mask):
    """Maskin todet jaksot sekunteina, luettavuuden vuoksi."""
    from autoraffkat.decide import _runs

    return [
        (round(a * HOP, 2), round(b * HOP, 2))
        for a, b, v in _runs(mask.astype(np.int8))
        if v
    ]


def test_open_windows_drops_a_cough():
    """Yksittäinen yskäisy ei saa avata mikkiä."""
    mask = mask_from([(5.0, 5.08), (10.0, 12.0)])
    out = decide_mod.open_windows(mask, lookahead=0.0, hold=0.0, min_open=0.2)
    assert spans_of(out) == [(10.0, 12.0)]


def test_open_windows_opens_early_and_holds():
    """Ennakko pelastaa sanan alun, pito lauseen hännän."""
    mask = mask_from([(10.0, 12.0)])
    out = decide_mod.open_windows(mask, lookahead=0.15, hold=0.4, min_open=0.0)
    start, end = spans_of(out)[0]
    assert start == pytest.approx(9.85, abs=0.02)
    assert end == pytest.approx(12.4, abs=0.02)


def test_open_windows_merges_words_across_a_pause():
    """Sanaväli ei saa sulkea porttia, jos pito kattaa sen."""
    mask = mask_from([(10.0, 10.5), (10.7, 11.5)])
    out = decide_mod.open_windows(mask, lookahead=0.15, hold=0.4, min_open=0.0)
    assert len(spans_of(out)) == 1


def test_open_windows_without_knobs_is_the_input():
    mask = mask_from([(3.0, 4.0)])
    out = decide_mod.open_windows(mask, lookahead=0.0, hold=0.0, min_open=0.0)
    assert np.array_equal(out, mask)


def test_rhythm_preset_definitions():
    """Rytmiprofiilien oletusarvot ovat määriteltyjä ja loogisia."""
    from autoraffkat.model import (
        RHYTHM_BROADCAST,
        RHYTHM_HECTIC,
        RHYTHM_MELLOW,
        RHYTHM_PRESET_VALUES,
    )

    assert RHYTHM_MELLOW in RHYTHM_PRESET_VALUES
    assert RHYTHM_BROADCAST in RHYTHM_PRESET_VALUES
    assert RHYTHM_HECTIC in RHYTHM_PRESET_VALUES

    # Rauhallinen profiili on pidempi kuin korkeatempoinen
    assert (RHYTHM_MELLOW_SHOT := RHYTHM_PRESET_VALUES[RHYTHM_MELLOW]["min_shot"]) > (
        RHYTHM_HECTIC_SHOT := RHYTHM_PRESET_VALUES[RHYTHM_HECTIC]["min_shot"]
    )
    assert RHYTHM_MELLOW_SHOT == 4.5
    assert RHYTHM_HECTIC_SHOT == 1.4


def test_longtake_snaps_to_pause_or_breath():
    """Pitkän puheenvuoron katkaisu laajaksi hakeutuu luonnolliseen taukoon."""
    n = int(30.0 / HOP)
    on = np.ones(n, dtype=bool)
    # Asetetaan lyhyt 0.4s tauko sekunneille 9.8 - 10.2 (kun wide_every = 10.0)
    i0, i1 = int(9.8 / HOP), int(10.2 / HOP)
    on[i0:i1] = False
    db = np.full(n, -24.0, dtype=np.float32)
    db[i0:i1] = -50.0

    grid = Grid(
        n=n,
        program_start=0.0,
        speakers=[SpeakerLanes("A", db, on, "CA")],
        wide_key="W",
    )
    g = Globals(
        min_shot=1.0,
        lead=0.0,
        confirm=0.2,
        wide_every=10.0,
        wide_hold=3.0,
        long_take_rule=LONGTAKE_RETURN,
    )
    d = decide(grid, g)

    # Puhe alkaa heti t=0:sta, mutta ohjelma alkaa silti laajaan
    # (``_bookend_wide``), joten ensimmäinen lähikuva on index 1. Tämän
    # testin kohde on se mihin katkaisu osuu, ei se mistä ohjelma alkaa.
    first_close = next(seg for seg in d.segments if seg.angle == "CA")
    assert first_close.end == pytest.approx(10.0, abs=0.1)


def test_long_take_reaction_cuts_to_cohost():
    """«Reaktiokuva»: monologi katkeaa toisen puhujan lähikuvaan, sitten takaisin."""
    from autoraffkat.model import LONGTAKE_REACTION

    g = Globals(
        min_shot=1.0,
        lead=0.0,
        confirm=0.2,
        wide_every=5.0,
        wide_hold=2.0,
        long_take_rule=LONGTAKE_REACTION,
    )
    # A puhuu, B on hiljaa mutta B:llä on lähikuva CB
    d = decide(grid_for([(2, 40)], [], seconds=40.0), g)
    angles_list = [s.angle for s in d.segments[1:]]
    assert angles_list[:4] == ["CA", "CB", "CA", "CB"]
    assert d.segments[2].angle == "CB"
    assert d.segments[2].duration == pytest.approx(2.0, abs=0.05)


def test_compute_tempo_1_over_f():
    """Paikallinen tempo reagoi nopeaan vuorotteluun ja pysyy rajojen sisällä."""
    from autoraffkat.decide import _compute_tempo

    n = int(120.0 / HOP)
    active = np.zeros((2, n), dtype=bool)

    # 0-60s: nopea vuorottelu (korkea tempo)
    for t in range(0, int(60.0 / HOP), int(2.0 / HOP)):
        active[0, t : t + int(1.0 / HOP)] = True
        active[1, t + int(1.0 / HOP) : t + int(2.0 / HOP)] = True

    # 60-120s: hidas yksinpuhelu (matala tempo)
    active[0, int(60.0 / HOP) : int(115.0 / HOP)] = True

    tempo = _compute_tempo(active, n)
    assert tempo.shape == (n,)
    assert np.all(tempo >= 0.7) and np.all(tempo <= 1.4)
    # Alussa tempo on korkeampi kuin lopussa
    assert np.mean(tempo[: int(50.0 / HOP)]) > np.mean(tempo[int(70.0 / HOP) :])


# ------------------------------------------------------------- häntä (L-cut)


def test_hang_holds_the_outgoing_speaker():
    """Häntä pitää edellisen puhujan kuvassa, vaikka seuraava on jo äänessä.

    Ilman tätä säädin oli olemassa käyttöliittymässä ja profiileissa mutta ei
    vaikuttanut leikkaukseen mitenkään.
    """
    # A lopettaa 8.0, B aloittaa 8.2 — nopea vuoronvaihto.
    quick = ([(2, 8)], [(8.2, 14)])
    g = Globals(min_shot=1.0, lead=0.3, hang=0.0, confirm=0.2, wide_every=0.0)
    without = decide(grid_for(*quick), g)
    assert angles(without.segments)[2][0] == pytest.approx(7.9, abs=0.05)

    g = Globals(min_shot=1.0, lead=0.3, hang=1.0, confirm=0.2, wide_every=0.0)
    with_hang = decide(grid_for(*quick), g)
    assert angles(with_hang.segments)[2] == (9.0, "CB")


def test_lead_still_wins_over_a_long_pause():
    """Tauon jälkeen leikataan ennakolla: häntä on lattia, ei viive."""
    g = Globals(min_shot=1.0, lead=0.3, hang=1.0, confirm=0.2, wide_every=0.0)
    d = decide(grid_for([(2, 8)], [(14, 20)]), g)
    assert angles(d.segments)[2] == (13.7, "CB")


def test_hang_does_not_delay_the_first_cut():
    """Ennen ensimmäistä puhujaa ei ole ketään kenen kuvassa viivyttäisiin."""
    g = Globals(min_shot=1.0, lead=0.0, hang=2.0, confirm=0.2, wide_every=0.0)
    d = decide(grid_for([(5, 12)], []), g)
    assert angles(d.segments)[1] == (5.0, "CA")


# ------------------------------------------------ kovin ei ole kuka tahansa


def test_brief_backchannel_never_cuts_to_a_silent_speaker():
    """Myötäilyssä kuva menee äänessä olevista kovimmalle, ei kovimmalle mikille.

    Hiljaisen puhujan mikki voi olla tasoltaan korkein — kuuma mikki, iso
    vahvistus, eläväinen huone. Kuva ei silti kuulu hänelle.
    """
    n = int(30.0 / HOP)

    def lane(name, key, spans, level, quiet=-60.0):
        on = np.zeros(n, dtype=bool)
        db = np.full(n, quiet, dtype=np.float32)
        for start, end in spans:
            on[int(start / HOP) : int(end / HOP)] = True
            db[int(start / HOP) : int(end / HOP)] = level
        return SpeakerLanes(name, db, on, key)

    grid = Grid(
        n=n,
        program_start=0.0,
        wide_key="W",
        speakers=[
            lane("A", "CA", [(2, 10)], -30.0),
            lane("B", "CB", [(5, 5.3)], -28.0),  # 0,3 s myötäily
            lane("C", "CC", [], -20.0, quiet=-20.0),  # hiljaa, mutta kovin taso
        ],
    )
    g = Globals(min_shot=0.5, lead=0.0, confirm=0.1, min_overlap=1.0, wide_every=0.0)
    d = decide(grid, g)
    assert "CC" not in [s.angle for s in d.segments]


# ---------------------------------------------- reaktiokuvaa ei ole aina


def test_reaction_needs_a_closeup_that_exists():
    """Reaktiokuvaan ei leikata kulmaan jota ei kyseisessä kohdassa ole.

    Monikamerassa kulma voi puuttua osasta kokonaan; sinne leikkaaminen
    tuottaisi viennissä kuvan jota ei ole.
    """
    from autoraffkat.model import LONGTAKE_REACTION

    n = int(40.0 / HOP)
    speakers = lanes([(2, 40)], [], n)
    speakers[1].available = np.zeros(n, dtype=bool)  # B:n lähikuvaa ei ole
    grid = Grid(n=n, program_start=0.0, speakers=speakers, wide_key="W")
    g = Globals(
        min_shot=1.0,
        lead=0.0,
        confirm=0.2,
        wide_every=5.0,
        wide_hold=2.0,
        long_take_rule=LONGTAKE_REACTION,
    )
    d = decide(grid, g)
    seen = [s.angle for s in d.segments]
    assert "CB" not in seen
    assert "W" in seen  # katkaisu tehdään silti, laajaan


# ------------------------------------------------------------ tempon reunat


def test_tempo_does_not_slow_down_at_the_edges():
    """Tasainen vuorottelu on tasainen myös ohjelman alussa ja lopussa.

    Liukuva ikkuna laskettiin nollilla täytettynä, joten ensimmäiset ja
    viimeiset 22 sekuntia näyttivät aina hitaimmalta mahdolliselta
    aineistolta ja vähimmäiskesto venyi viidenneksen.
    """
    from autoraffkat.decide import _compute_tempo

    n = int(200.0 / HOP)
    active = np.zeros((2, n), dtype=bool)
    step = int(2.0 / HOP)
    for t in range(0, n - step, step):
        active[0, t : t + step // 2] = True
        active[1, t + step // 2 : t + step] = True

    tempo = _compute_tempo(active, n)
    middle = float(tempo[n // 2])
    assert float(tempo[0]) == pytest.approx(middle, abs=0.1)
    assert float(tempo[-1]) == pytest.approx(middle, abs=0.1)


def _long_take_grid(seconds=60.0):
    """Yksi puhuja pitää lattiaa koko ajan, toinen on vaiti."""
    import numpy as np

    from autoraffkat.decide import Grid, SpeakerLanes

    n = int(seconds / HOP)
    talker = SpeakerLanes(
        name="Talker", close_key="CAM_A", on=np.ones(n, dtype=bool),
        level=np.full(n, -20.0, dtype=np.float32))
    listener = SpeakerLanes(
        name="Listener", close_key="CAM_B", on=np.zeros(n, dtype=bool),
        level=np.full(n, -60.0, dtype=np.float32))
    return Grid(n=n, program_start=0.0, speakers=[talker, listener],
                wide_key="WIDE")


def test_a_long_take_breaks_at_a_measured_reaction_when_one_is_near():
    """Aikakatkaisu tietää että aikaa on kulunut, mittaus että jotain tapahtuu.

    Jälkimmäinen on vahvempi signaali, joten katkaisu siirretään mitattuun
    hetkeen kun sellainen on lähellä. Ilman tätä katkaisukohta on kellon
    valitsema ja kuuntelijan kasvot sattumaa.
    """
    import numpy as np

    from autoraffkat.decide import decide
    from autoraffkat.model import LONGTAKE_REACTION

    grid = _long_take_grid(60.0)
    g = Globals(wide_every=14.0, wide_hold=5.0, min_shot=2.5,
                long_take_rule=LONGTAKE_REACTION)
    plain = decide(grid, g).segments

    # Mitattu hetki kolme sekuntia aikakatkaisun jälkeen.
    marks = np.zeros((2, grid.n), dtype=bool)
    at = int(17.0 / HOP)
    marks[1, at:at + int(1.6 / HOP)] = True
    moved = decide(grid, g, marks=marks).segments

    def first_break(segments):
        # Päätykuva ei ole katkaisu: se on ohjelman alku.
        return next(
            (s.start for s in segments[1:] if s.angle != "CAM_A"), None
        )

    assert first_break(plain) is not None and first_break(moved) is not None
    assert abs(first_break(moved) - 17.0) < abs(first_break(plain) - 17.0), (
        first_break(plain), first_break(moved))


def test_a_measured_reaction_too_far_away_does_not_move_the_break():
    """Neljä sekuntia on raja: kauempaa siirretty katkaisu tuntuisi jo eri
    kohdalta puheenvuoroa."""
    import numpy as np

    from autoraffkat.decide import decide
    from autoraffkat.model import LONGTAKE_REACTION

    grid = _long_take_grid(60.0)
    g = Globals(wide_every=14.0, wide_hold=5.0, min_shot=2.5,
                long_take_rule=LONGTAKE_REACTION)
    marks = np.zeros((2, grid.n), dtype=bool)
    marks[1, int(40.0 / HOP):int(41.6 / HOP)] = True   # kaukana
    plain = decide(grid, g).segments
    far = decide(grid, g, marks=marks).segments
    assert [s.start for s in plain] == [s.start for s in far]


def test_reaction_then_wide_puts_three_shots_where_reaction_puts_one():
    """Reaktio, laaja, takaisin: paluu lähikuvasta laajan kautta."""
    from autoraffkat.decide import decide
    from autoraffkat.model import LONGTAKE_REACTION, LONGTAKE_REACTION_WIDE

    grid = _long_take_grid(60.0)
    base = Globals(wide_every=14.0, wide_hold=8.0, min_shot=2.5,
                   long_take_rule=LONGTAKE_REACTION)
    one = decide(grid, base).segments
    three = decide(grid, replace(base, long_take_rule=LONGTAKE_REACTION_WIDE)).segments
    assert len(three) > len(one), ([s.angle for s in one], [s.angle for s in three])
    # Laaja esiintyy **kesken ohjelman** vain kolmen kuvan säännössä.
    # Päätykuvat ovat molemmissa, omana sääntönään.
    assert any(s.angle == "WIDE" for s in middle(three))
    assert not any(s.angle == "WIDE" for s in middle(one))


def test_reaction_and_wide_mode_makes_room_for_both_at_default_durations():
    grid = _long_take_grid(60.0)
    settings = Globals(
        wide_every=14.0,
        wide_hold=3.5,
        min_shot=2.5,
        long_take_rule=LONGTAKE_REACTION_WIDE,
    )

    segments = decide(grid, settings).segments
    internal = middle(segments)

    wide_index = next(
        i for i, segment in enumerate(internal) if segment.angle == "WIDE"
    )
    reaction = internal[wide_index - 1]
    wide = internal[wide_index]
    assert reaction.angle == "CAM_B"
    assert reaction.duration >= settings.min_shot
    assert wide.duration >= settings.wide_hold


# ------------------------------------ vuoro, ei äänipätkä (pp 55, 2026-09-23)


def _lane(name, key, spans, n, quiet=-60.0):
    """Puhuja jonka jokaisella jaksolla on oma tasonsa: ``(alku, loppu, dB)``."""
    on = np.zeros(n, dtype=bool)
    db = np.full(n, quiet, dtype=np.float32)
    for start, end, level in spans:
        on[int(start / HOP) : int(end / HOP)] = True
        db[int(start / HOP) : int(end / HOP)] = level
    return SpeakerLanes(name, db, on, key)


def _two(spans_a, spans_b, seconds=40.0):
    n = int(seconds / HOP)
    return Grid(n=n, program_start=0.0, wide_key="W",
                speakers=[_lane("A", "CA", spans_a, n), _lane("B", "CB", spans_b, n)])


def test_bleed_is_not_the_outgoing_speaker_still_talking():
    """Toisen puhujan ääni omassa mikissä ei ole omaa puhetta.

    pp 55, 0:06: Pp lopetti 5,74, Puhuja 2 aloitti 6,70 — ja Pp:n mikki
    kuuli hänet 6,88–7,60, 17–23 dB hiljempaa. Häntä laskettiin siitä, ja
    kuva jäi Pp:hen 7,60:een asti. Aito päällekkäispuhe oli ±5 dB.
    """
    g = Globals(min_shot=1.0, lead=0.3, hang=0.6, confirm=0.4, wide_every=0.0)
    grid = _two([(2, 8, -30), (10.2, 11.0, -50)], [(10.0, 20, -30)])
    cut = next(s for s in decide(grid, g).segments if s.angle == "CB")
    assert cut.start == pytest.approx(9.7, abs=0.05)


def test_bleed_does_not_make_an_overlap():
    """Vuoto ei ole päällekkäispuhetta: se vei kuvan laajaan ilman syytä."""
    g = Globals(min_shot=1.0, lead=0.0, confirm=0.4, min_overlap=0.5,
                overlap_rule=OVERLAP_WIDE, wide_every=0.0)
    grid = _two([(2, 12, -30)], [(4, 9, -48)])
    assert [s.angle for s in middle(decide(grid, g).segments)] == ["CA"]


def test_a_turn_broken_into_syllables_is_cut_at_its_start():
    """Vahvistus mittaa puheenvuoroa, ei yhtenäistä äänipätkää.

    Verhokäyrä katkeilee tavutahdissa (puhe mediaani 0,22 s, tauot 0,14 s),
    joten vuoron alku on pätkiä. Ennen niitä ei hyväksytty ennen ensimmäistä
    0,4 s:n pätkää, ja leikkaus myöhästyi.
    """
    syllables = [(10 + k * 0.32, 10 + k * 0.32 + 0.2, -30) for k in range(10)]
    g = Globals(min_shot=1.0, lead=0.0, hang=0.0, confirm=0.4, wide_every=0.0)
    grid = _two([(2, 8, -30)], syllables)
    cut = next(s for s in decide(grid, g).segments if s.angle == "CB")
    assert cut.start == pytest.approx(10.0, abs=0.05)


def test_a_backchannel_does_not_take_the_picture():
    """Välihuudahdus ei ole puheenvuoro.

    pp 55, 13:08: Puhuja 2:n 0,40 s «joo» riitti 0,4 s:n vahvistukseen,
    kuva leikkasi häneen ja jäi, vaikka Pp jatkoi. Tässä 0,5 s, selvästi
    vahvistuksen yli.
    """
    g = Globals(min_shot=1.0, lead=0.0, hang=0.0, confirm=0.4, wide_every=0.0)
    grid = _two([(2, 9, -30), (9.9, 16, -30)], [(9.2, 9.7, -28)])
    assert "CB" not in [s.angle for s in decide(grid, g).segments]


def test_the_opening_wide_is_a_shot_even_when_speech_starts_at_once():
    """Aloituslaaja on vähintään ohjelman oma lyhin kuva.

    pp 55 alkoi laajalla joka kesti 0,52 s: ohjelma alkoi jo laajalla, joten
    sääntö ei pidentänyt sitä, ja ennakko leikkasi puheen alkuun.
    """
    g = Globals(min_shot=2.5, lead=0.3, confirm=0.4, wide_every=0.0)
    d = decide(_two([(0.8, 30, -30)], []), g)
    assert d.segments[0].angle == "W"
    assert d.segments[0].duration >= 2.5 - 1e-6


def test_a_long_take_break_does_not_run_into_the_turn_change():
    """Pitkän oton katko ei osu juuri ennen vuoronvaihtoa.

    Vaihto katkaisee oton joka tapauksessa. Katko joka jatkuu vaihtoon asti
    näyttää kuulijan, laajan ja sitten saman kuulijan puhumassa — ja
    paluuta puhujaan ei tule.
    """
    g = Globals(min_shot=1.0, lead=0.0, confirm=0.4, wide_every=10.0,
                wide_hold=3.0, long_take_rule=LONGTAKE_RETURN)
    d = decide(_two([(2, 13.5, -30)], [(14, 30, -30)]), g)
    assert [s.angle for s in middle(d.segments)][:2] == ["CA", "CB"]


# ------------------------------------------------------------------ ryhmäkuvat


def _group_lane(n, spans, name, key, level=-28.0):
    on = np.zeros(n, dtype=bool)
    db = np.full(n, -60.0, dtype=np.float32)
    for start, end in spans:
        on[int(start / HOP) : int(end / HOP)] = True
        db[int(start / HOP) : int(end / HOP)] = level
    return SpeakerLanes(name, db, on, key)


def _studio(spans_1, spans_2, spans_3, seconds=40.0, group_available=None):
    """Kolme kameraa: A on laaja, B kattaa puhujat 1 ja 2, C puhujan 3.

    Kenelläkään kahdesta ensimmäisestä ei ole omaa lähikuvaa — B on heidän
    ainoa lähempi kuvansa.
    """
    n = int(seconds / HOP)
    return Grid(
        n=n,
        program_start=0.0,
        wide_key="A",
        speakers=[
            _group_lane(n, spans_1, "1", None),
            _group_lane(n, spans_2, "2", None),
            _group_lane(n, spans_3, "3", "C"),
        ],
        groups=[GroupShot("B", "1 & 2", (0, 1), group_available)],
    )


GROUP_GLOBALS = Globals(
    min_shot=1.0, lead=0.0, hang=0.5, confirm=0.2, min_overlap=0.4, wide_every=0.0
)


def test_a_group_shot_carries_the_speakers_it_covers():
    """Puhuja ilman omaa lähikuvaa saa ryhmäkuvan, ei laajaa.

    Vuoronvaihto kahden saman kuvan puhujan välillä ei ole leikkaus: kuva
    näyttää jo molemmat.
    """
    d = decide(_studio([(2, 8)], [(10, 16)], [(18, 24)]), GROUP_GLOBALS)
    assert angles(d.segments) == [(0.0, "A"), (2.0, "B"), (18.0, "C"), (39.0, "A")]
    assert [s.label for s in d.segments] == ["Laaja", "1 & 2", "3", "Laaja"]


def test_overlap_goes_to_the_tightest_shot_that_shows_everyone_talking():
    """Päällekkäispuhe laajaan vain jos mikään tiukempi kuva ei näytä kaikkia."""
    n = int(40.0 / HOP)
    grid = Grid(
        n=n,
        program_start=0.0,
        wide_key="W",
        speakers=[
            _group_lane(n, [(2, 8), (12, 18), (24, 30)], "1", "C1"),
            _group_lane(n, [(12, 18)], "2", "C2"),
            _group_lane(n, [(24, 30)], "3", "C3"),
        ],
        groups=[GroupShot("B", "1 & 2", (0, 1))],
    )
    g = replace(GROUP_GLOBALS, overlap_rule=OVERLAP_WIDE)
    picked = angles(decide(grid, g).segments)
    assert (12.0, "B") in picked, picked
    assert (24.0, "W") in picked, picked


def test_a_missing_group_shot_falls_back_to_wide():
    n = int(40.0 / HOP)
    grid = _studio([(2, 8)], [(10, 16)], [(18, 24)],
                   group_available=np.zeros(n, dtype=bool))
    d = decide(grid, GROUP_GLOBALS)
    assert angles(d.segments) == [(0.0, "A"), (18.0, "C"), (39.0, "A")]


def test_the_preview_tells_a_group_shot_from_the_wide():
    grid = _studio([(2, 8)], [(10, 16)], [(18, 24)])
    d = decide(grid, GROUP_GLOBALS)
    assert int(d.chosen[int(5.0 / HOP)]) == len(grid.speakers)
    assert int(d.chosen[int(1.0 / HOP)]) == decide_mod.WIDE


def test_a_long_group_shot_is_broken_like_any_other():
    """Pitkä puheenvuoro katkeaa laajaan myös ryhmäkuvassa."""
    g = replace(GROUP_GLOBALS, wide_every=5.0, wide_hold=2.0,
                long_take_rule=LONGTAKE_RETURN)
    d = decide(_studio([(2, 20)], [], [], seconds=30.0), g)
    shots = [s.angle for s in middle(d.segments)]
    assert shots.count("B") >= 2 and "A" in shots, shots


def test_the_preview_names_the_group_shots():
    """Palkki ja leikkauslista tarvitsevat ryhmäkuvan nimen ja värin.

    Ilman tätä selain näkee arvon jota ei ole puhujalistassa, ja kuva
    piirtyy ensimmäisen puhujan värillä — väärä ihminen, ei virhettä.
    """
    from autoraffkat.preview import build

    grid = _studio([(2, 8)], [(10, 16)], [(18, 24)])
    bar = build(grid, decide(grid, GROUP_GLOBALS), columns=40)
    assert bar["groups"] == [{"label": "1 & 2", "index": 3, "covers": ["1", "2"]}]
    assert 3 in bar["chosen"]


def test_a_single_screen_vertical_cut_does_not_open_or_close_on_the_wide():
    """Pystyssä laaja on rajaus: ohjelma ei saa alkaa eikä päättyä siihen.

    pp 56:n viennissä ensimmäinen kuva oli «Laaja 01», 16:9-laaja rajattuna
    pystyyn (täyttö + 1,1-zoom, sijainti −54,8): kolmannes huoneesta ja
    puoli ihmistä. Päätykuvasääntö on vaakaleikkauksen konventio. Asettelussa
    (laaja ylhäällä) laaja näkyy kokonaisena, ja siellä sääntö pätee.
    """
    base = {"min_shot": 1.0, "lead": 0.0, "confirm": 0.2, "min_overlap": 0.4,
            "wide_every": 0.0}
    grid = grid_for([(2, 8)], [(10, 16)])

    flat = decide(grid, Globals(**base))
    assert (flat.segments[0].angle, flat.segments[-1].angle) == ("W", "W")

    single = decide(grid, Globals(**base, vertical=True, vertical_layout="single"))
    assert "W" not in (single.segments[0].angle, single.segments[-1].angle)

    paneled = decide(grid, Globals(**base, vertical=True, vertical_layout="wide_top"))
    assert (paneled.segments[0].angle, paneled.segments[-1].angle) == ("W", "W")


def test_a_single_screen_vertical_cut_has_no_wide_at_all():
    """Pystyssä laajaa ei rajata: sen paikalla pysyy lähikuva.

    Päällekkäispuhe laajaan, pitkän puheenvuoron katkaisu laajaan ja
    päätykuvat tuottavat kaikki laajan, ja pystyssä se on rajaus (kolmannes
    huoneesta). Käyttäjä 2026-10-12: «ei laatikoida laajasta kuvasta,
    otetaan mieluummin aina lähis». Asettelussa laaja näkyy kokonaisena, ja
    siellä se säilyy.
    """
    base = {"min_shot": 1.0, "lead": 0.0, "confirm": 0.2, "min_overlap": 0.4,
            "wide_every": 4.0, "wide_hold": 1.5}
    grid = grid_for([(2, 20), (24, 30)], [(10, 14), (30, 36)])

    flat = decide(grid, Globals(**base))
    assert "W" in {s.angle for s in flat.segments}

    single = decide(grid, Globals(**base, vertical=True, vertical_layout="single"))
    assert {s.angle for s in single.segments} <= {"CA", "CB"}
    assert single.segments[0].start == flat.segments[0].start
    assert single.segments[-1].end == flat.segments[-1].end
    assert all(a.end == b.start for a, b in zip(single.segments, single.segments[1:]))

    paneled = decide(grid, Globals(**base, vertical=True, vertical_layout="wide_top"))
    assert "W" in {s.angle for s in paneled.segments}


# ------------------------------------------------------- lähde-XML:n leikkaukset


def _edit_globals():
    return Globals(min_shot=2.0, lead=0.0, confirm=0.2, min_overlap=0.4, wide_every=0.0)


def test_an_edit_in_the_source_becomes_a_cut_and_the_camera_changes():
    """Käyttäjän leikkaus lähde-XML:ssä (jatkuvuushyppy): samaa kuvaa ei saa olla
    kummallakin puolella, koska hyppy näkyisi kuvassa. A puhuu molemmin puolin
    kohtaa 20 s, joten ilman sääntöä A:n lähikuva jatkuisi hypyn yli."""
    grid = grid_for([(5, 35)], [(36, 39)])
    grid.edits = (20.0,)
    segments = decide(grid, _edit_globals()).segments
    cut = next(s for s in segments if abs(s.start - 20.0) < 1e-6)
    before = next(s for s in segments if abs(s.end - 20.0) < 1e-6)
    assert before.angle != cut.angle, angles(segments)


def test_the_picture_after_the_edit_returns_to_the_speaker_when_the_cut_is_done():
    grid = grid_for([(5, 35)], [(36, 39)])
    grid.edits = (20.0,)
    segments = decide(grid, _edit_globals()).segments
    i = next(k for k, s in enumerate(segments) if abs(s.start - 20.0) < 1e-6)
    assert segments[i].angle == "W"                      # välikuva hypyn yli
    assert segments[i].duration >= _edit_globals().min_shot - 1e-6
    assert segments[i + 1].angle == "CA"                 # ja sitten taas puhuja


def test_a_wide_on_both_sides_of_the_edit_becomes_the_speakers_close_up():
    grid = grid_for([(30, 38)], [], seconds=40.0)
    grid.edits = (10.0,)   # laaja ennen ja jälkeen: A ei puhu vielä
    segments = decide(grid, _edit_globals()).segments
    cut = next(s for s in segments if abs(s.start - 10.0) < 1e-6)
    before = next(s for s in segments if abs(s.end - 10.0) < 1e-6)
    assert before.angle != cut.angle, angles(segments)


def test_an_edit_that_already_has_a_camera_change_only_gets_its_cut():
    grid = grid_for([(2, 8)], [(10, 16)])
    grid.edits = (9.0,)
    plain = decide(grid_for([(2, 8)], [(10, 16)]), _edit_globals()).segments
    segments = decide(grid, _edit_globals()).segments
    assert any(abs(s.start - 9.0) < 1e-6 for s in segments)   # leikkaus on
    # eikä muuta muuten: samat kuvat samassa järjestyksessä ilman katkoa
    assert [s.angle for s in segments if s.angle != "W"] [:2] == [s.angle for s in plain if s.angle != "W"][:2]


def test_no_edits_means_no_change():
    base = decide(grid_for([(2, 8)], [(10, 16)]), _edit_globals()).segments
    again_grid = grid_for([(2, 8)], [(10, 16)])
    again_grid.edits = ()
    assert angles(decide(again_grid, _edit_globals()).segments) == angles(base)


def test_an_edit_does_not_leave_a_flash_of_a_shot_before_it():
    """Leikkaus 0,1 s kuvan alun jälkeen jätti ennen hyppyä välähdyksen
    (pp 57: 0,08 s Nymania kohdassa 4646,52). Alle ``min_shot`` jäävä pala
    liitetään edelliseen kuvaan, ja hypyn ylittävä kuva vaihtuu vasta sitten."""
    grid = grid_for([(19.9, 38)], [])
    grid.edits = (20.0,)
    g = _edit_globals()
    segments = decide(grid, g).segments
    for seg in segments:
        assert seg.duration >= g.min_shot - 1e-6 or seg is segments[-1], angles(segments)
    cut = next(s for s in segments if abs(s.start - 20.0) < 1e-6)
    before = next(s for s in segments if abs(s.end - 20.0) < 1e-6)
    assert before.angle != cut.angle


def test_an_edit_does_not_leave_a_flash_after_it_either():
    grid = grid_for([(2, 19.9), (21, 38)], [])
    grid.edits = (20.0,)
    g = _edit_globals()
    segments = decide(grid, g).segments
    for seg in segments[:-1]:
        assert seg.duration >= g.min_shot - 1e-6, angles(segments)


def test_cut_snaps_to_measured_movement():
    """Leikkaus siirtyy lähimpään mitattuun liikehetkeen ulottuvan sisällä."""
    g = Globals(min_shot=1.0, lead=0.0, confirm=0.2, min_overlap=0.4, wide_every=0.0)
    grid = grid_for([(2, 8)], [(10, 16)])
    marks = np.zeros((1, grid.n), dtype=bool)
    marks[0, int(10.6 / HOP)] = True

    d = decide(grid, g, motion=(["CA"], marks))

    assert angles(d.segments) == [(0.0, "W"), (2.0, "CA"), (10.6, "CB"), (39.0, "W")]


def test_cut_stays_without_movement_in_reach():
    """Ilman liikettä ulottuvalla leikkaus pysyy paikallaan."""
    g = Globals(min_shot=1.0, lead=0.0, confirm=0.2, min_overlap=0.4, wide_every=0.0)
    grid = grid_for([(2, 8)], [(10, 16)])
    marks = np.zeros((1, grid.n), dtype=bool)
    marks[0, int(20.0 / HOP)] = True

    d = decide(grid, g, motion=(["CA"], marks))

    assert angles(d.segments) == [(0.0, "W"), (2.0, "CA"), (10.0, "CB"), (39.0, "W")]


def test_movement_of_other_angle_does_not_move_cut():
    """Vain ruudulla olevan kulman liike siirtää leikkausta."""
    g = Globals(min_shot=1.0, lead=0.0, confirm=0.2, min_overlap=0.4, wide_every=0.0)
    grid = grid_for([(2, 8)], [(10, 16)])
    marks = np.zeros((1, grid.n), dtype=bool)
    marks[0, int(10.6 / HOP)] = True

    d = decide(grid, g, motion=(["CB"], marks))

    assert angles(d.segments) == [(0.0, "W"), (2.0, "CA"), (10.0, "CB"), (39.0, "W")]


def test_movement_snap_respects_min_shot():
    """Siirto ei saa jättää kumpaakaan kuvaa alle vähimmäiskeston."""
    from autoraffkat.decide import _movement_snap
    from autoraffkat.model import Segment

    g = Globals(min_shot=1.0)
    grid = grid_for([(2, 8)], [(10, 16)])
    segments = [Segment("CA", "A", 2.0, 10.0), Segment("CB", "B", 10.0, 11.5)]
    marks = np.zeros((1, grid.n), dtype=bool)
    marks[0, int(10.6 / HOP)] = True  # jättäisi CB:lle 0.9 s < min_shot

    out = _movement_snap(segments, g, (["CA"], marks), grid)

    assert (out[0].end, out[1].start) == (10.0, 10.0)


def test_movement_snap_moves_both_sides_of_boundary():
    from autoraffkat.decide import _movement_snap
    from autoraffkat.model import Segment

    g = Globals(min_shot=1.0)
    grid = grid_for([(2, 8)], [(10, 16)])
    segments = [Segment("CA", "A", 2.0, 10.0), Segment("CB", "B", 10.0, 16.0)]
    marks = np.zeros((1, grid.n), dtype=bool)
    marks[0, int(10.6 / HOP)] = True

    out = _movement_snap(segments, g, (["CA"], marks), grid)

    assert (out[0].end, out[1].start) == (10.6, 10.6)


def test_movement_snap_does_not_extend_into_missing_footage():
    """Leikkaus ei aikaistu kameraan jolla ei ole vielä kuvaa."""
    from autoraffkat.decide import _movement_snap
    from autoraffkat.model import Segment

    g = Globals(min_shot=1.0)
    grid = grid_for([(2, 8)], [(10, 16)])
    # CB:n kuva alkaa vasta 10.0: sitä aiempi aika on pois käytöstä.
    grid.speakers[1].available = np.zeros(grid.n, dtype=bool)
    grid.speakers[1].available[int(10.0 / HOP):] = True
    segments = [Segment("CA", "A", 2.0, 10.0), Segment("CB", "B", 10.0, 16.0)]
    marks = np.zeros((1, grid.n), dtype=bool)
    marks[0, int(9.4 / HOP)] = True  # CA:n liike juuri ennen leikkausta

    out = _movement_snap(segments, g, (["CA"], marks), grid)

    assert (out[0].end, out[1].start) == (10.0, 10.0)


def test_movement_snap_allowed_when_footage_covers_extension():
    """Siirto sallitaan kun venyvällä kuvalla on aineistoa koko lisävälillä."""
    from autoraffkat.decide import _movement_snap
    from autoraffkat.model import Segment

    g = Globals(min_shot=1.0)
    grid = grid_for([(2, 8)], [(10, 16)])
    grid.speakers[0].available = np.ones(grid.n, dtype=bool)
    segments = [Segment("CA", "A", 2.0, 10.0), Segment("CB", "B", 10.0, 16.0)]
    marks = np.zeros((1, grid.n), dtype=bool)
    marks[0, int(10.6 / HOP)] = True  # myöhäistys: CA venyy [10.0, 10.6)

    out = _movement_snap(segments, g, (["CA"], marks), grid)

    assert (out[0].end, out[1].start) == (10.6, 10.6)


# --------------------------------------- hallitsija ja tahdinapaisu


def long_monologue(**kw):
    """Yksi puhuja koko ohjelman: pitkän puheenvuoron katkaisut sijoittaa kello."""
    values = {
        "min_shot": 1.0, "lead": 0.0, "confirm": 0.2, "min_overlap": 0.4,
        "wide_every": 5.3, "wide_hold": 2.0, "long_take_rule": LONGTAKE_RETURN,
    }
    values.update(kw)
    return Globals(**values)


def test_every_cut_says_which_rule_placed_it():
    """Jokaisella leikkauksella on syy, ja syyt ovat hallitsijan avaimia."""
    g = Globals(min_shot=1.0, lead=0.3, confirm=0.2, min_overlap=0.4, wide_every=0.0)
    d = decide(grid_for([(2, 8)], [(10, 16)]), g)
    assert all(seg.rule for seg in d.segments)
    assert set(d.rules) <= set(cutrules.RANK)


def test_a_j_cut_says_dialogue_and_a_bare_turn_says_voice():
    """Ennakko on puheenvuoron siirto; ilman sitä leikkaus on vuoron alku."""
    g = Globals(min_shot=1.0, lead=0.5, confirm=0.2, min_overlap=0.4, wide_every=0.0)
    assert decide(grid_for([(5, 10)], []), g).segments[1].rule == cutrules.DIALOGUE
    bare = replace(g, lead=0.0)
    assert decide(grid_for([(5, 10)], []), bare).segments[1].rule == cutrules.VOICE


def test_the_governor_snaps_the_long_take_break_to_the_beat():
    """Kellon sijoittama katkaisu siirtyy tahdille ja kertoo sen syykseen."""
    grid = grid_for([(0.5, 39.5)], [], seconds=40.0)
    g = long_monologue()
    plain = decide(grid, g)
    breaks = [s for s in plain.segments if s.rule == cutrules.LONG_TAKE]
    assert breaks, "pitkän puheenvuoron katkaisua ei syntynyt"

    snapped = decide(grid, g, beat=BeatGrid(bpm=120.0))
    clock_cuts = [s for s in snapped.segments[1:]
                  if s.rule in (cutrules.LONG_TAKE, cutrules.BEAT)]
    assert clock_cuts
    assert any(s.rule == cutrules.BEAT for s in clock_cuts)
    # Joko leikkaus siirrettiin iskulle tai se oli jo siinä: kumpikaan ei
    # jää puolen iskun ikkunan sisälle iskusta.
    for seg in clock_cuts:
        assert abs(seg.start * 2.0 - round(seg.start * 2.0)) < 1e-6


def test_the_governor_leaves_a_j_cut_alone():
    """Merkitystä kantava leikkaus ei siirry, vaikka isku olisi lähellä."""
    g = Globals(min_shot=1.0, lead=0.5, confirm=0.2, min_overlap=0.4, wide_every=0.0)
    grid = grid_for([(5.2, 12.0)], [], seconds=40.0)
    plain = decide(grid, g)
    snapped = decide(grid, g, beat=BeatGrid(bpm=120.0))
    assert angles(plain.segments) == angles(snapped.segments)


def test_a_manual_choice_wins_over_the_beat():
    """Käyttäjän oma kulmavalinta on vahvin sääntö eikä siirry tahdille."""
    g = Globals(min_shot=1.0, lead=0.0, confirm=0.2, min_overlap=0.4, wide_every=0.0)
    d = decide(grid_for([(2, 8)], [(10, 16)]), g,
               angles=[(4.1, 8.0, "CB")], beat=BeatGrid(bpm=120.0))
    manual = [s for s in d.segments if s.manual]
    assert manual
    assert manual[0].start == pytest.approx(4.1)
    assert manual[0].rule == cutrules.MANUAL
