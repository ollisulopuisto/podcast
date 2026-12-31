"""Ristivuodon vähennys.

Testit mittaavat kahta asiaa, ja molemmat ovat pakollisia: vuoto lähtee, ja
kohteen oma puhe **ei** lähde. Pelkkä ensimmäinen menisi läpi myös
vähennyksellä joka syö puheen, ja se kuuluisi vasta viennin jälkeen.
"""

import numpy as np
import pytest

from speechmix import debleed

RATE = 48000


def _room(seconds=240.0, seed=3):
    """Kaksi vuorottelevaa puhujaa ja vuotopolku toisesta toiseen."""
    from scipy import signal as sig

    rng = np.random.default_rng(seed)
    n = int(RATE * seconds)
    t = np.arange(n) / RATE
    source = rng.normal(size=n) * (np.sin(2 * np.pi * 0.11 * t) > 0.0)
    own = rng.normal(size=n) * (np.sin(2 * np.pi * 0.11 * t) < -0.3)
    # Suora ääni 5 ms:n päässä ja kaksi varhaista heijastusta.
    leak = np.zeros(300)
    leak[240], leak[262], leak[290] = 0.18, -0.07, 0.04
    target = own + sig.fftconvolve(source, leak)[:n]
    solo_source = (source != 0) & (own == 0)
    solo_target = (own != 0) & (source == 0)
    return target, source, own, solo_source, solo_target


def test_bleed_goes_and_own_speech_stays():
    """Istutettu vuotopolku lähtee, eikä kohteen omaan puheeseen kosketa."""
    target, source, _, solo_source, solo_target = _room()
    _out, info = debleed.remove(target, source, RATE, solo_source, solo_target)

    assert info["reason"] == ""
    assert info["reduction_db"] > 20.0, f"vuotoa lähti vain {info['reduction_db']:.1f} dB"
    assert info["kept"] > 0.9999, "kohteen oma puhe muuttui"


@pytest.mark.parametrize("dither", [0.0, 2.0**-17])
def test_a_closed_microphone_stays_silent_and_does_not_spoil_the_rest(dither):
    """kuulas'n Auto-Silence vie suljetut kohdat nollina. Niissä ei ole vuotoa,
    joten vähennys toi sinne toisen puhujan käänteisenä, ja puolikas vuotopolku
    jätti auki oleviin kohtiin puolet vuodosta."""
    target, source, _, solo_source, solo_target = _room()
    second = np.arange(len(target)) // RATE
    closed = solo_source & (second % 4 < 2)
    target[closed] = 0.0
    target += dither * np.random.default_rng(5).uniform(-1, 1, len(target))
    out, info = debleed.remove(target, source, RATE, solo_source, solo_target)

    assert info["reason"] == ""
    assert info["reduction_db"] > 20.0, "auki olevissa kohdissa"
    assert info["kept"] > 0.9999
    # Reunoilla lohko voi olla osin auki.
    inside = closed & np.roll(closed, RATE // 50) & np.roll(closed, -RATE // 50)
    assert inside.sum() > 30 * RATE
    assert np.array_equal(out[inside], target[inside])


def test_the_time_a_microphone_was_closed_is_not_material():
    """Suljetusta mikistä ei opi vuotoa, vaikka toinen puhuisi kuinka pitkään."""
    target, source, _, solo_source, solo_target = _room(seconds=60.0)
    closed = solo_source & (np.arange(len(target)) >= 10 * RATE)
    target[closed] = 0.0
    out, info = debleed.remove(target, source, RATE, solo_source, solo_target)

    assert info["reason"] == "too_little"
    assert np.array_equal(out, target)


def test_a_subtraction_that_would_eat_speech_is_refused():
    """Väärä lähde ei saa johtaa puheen vähentämiseen.

    Tässä lähde on kohde itse, jolloin pienimmän neliösumman ratkaisu
    vähentäisi kohteen omaa puhetta lähes kokonaan. Tarkistus on olemassa
    juuri siksi, että estimaatti voi mennä pieleen hiljaa — liian vähän
    aineistoa, mikki joka on liikkunut, väärin valitut jaksot — eikä
    lopputulosta kuule kukaan ennen vientiä.
    """
    target, _, _, solo_source, solo_target = _room()
    out, info = debleed.remove(target, target, RATE, solo_source, solo_target)

    assert info["reason"] == "ate_speech"
    assert np.array_equal(out, target), "hylätty suodin päätyi silti tulokseen"


def test_too_little_solo_material_is_refused_and_says_so():
    """Muutamasta sekunnista estimoitu suodin sovittuu kohinaan."""
    target, source, _, solo_source, solo_target = _room(seconds=30.0)
    few = np.zeros_like(solo_source)
    few[: int(RATE * 5)] = solo_source[: int(RATE * 5)]
    out, info = debleed.remove(target, source, RATE, few, solo_target)

    assert info["reason"] == "too_little"
    assert np.array_equal(out, target)


def test_clean_tracks_are_left_alone():
    """Kun vuotoa ei ole, vähennystä ei tehdä eikä signaaliin kosketa."""
    _, source, own, solo_source, solo_target = _room()
    out, info = debleed.remove(own, source, RATE, solo_source, solo_target)

    # Kumpi tahansa syy kelpaa — polkua ei ole tai vähennettävää ei ole —
    # kunhan signaaliin ei kosketa.
    assert info["reason"] in ("no_path", "no_gain")
    assert np.array_equal(out, own)


def test_the_solo_mask_is_only_where_one_speaker_is_active():
    """Estimointijaksot: minä äänessä, kaikki muut vaiti."""
    from autoraffkat.audio import mix

    class Lane:
        def __init__(self, name, on):
            self.name, self.on = name, np.asarray(on, dtype=bool)

    class Grid:
        speakers = [
            Lane("A", [1, 1, 0, 0, 1]),
            Lane("B", [0, 1, 1, 0, 1]),
        ]

    solos = mix.solo_masks(Grid())
    assert list(solos["A"]) == [True, False, False, False, False]
    assert list(solos["B"]) == [False, False, True, False, False]
    # Yksi puhuja: ei ketään keneltä vuotaisi.
    class Alone:
        speakers = [Lane("A", [1, 1])]

    assert mix.solo_masks(Alone()) == {}
    assert mix.solo_masks(None) == {}


def test_the_partner_lands_on_the_same_timeline_moment():
    """Eri tiedostot, eri alut — vuotoa ei voi vähentää ennen kohdistusta."""
    from fractions import Fraction

    from autoraffkat.audio import mix

    class Placement:
        def __init__(self, offset, start, duration):
            self.offset = Fraction(offset)
            self.start = Fraction(start)
            self.duration = Fraction(duration)

        @property
        def end(self):
            return self.offset + self.duration

    class Item:
        # `path` mukana, koska `mix.track_of` kokoaa näistä `Track`in ja
        # `Track` kantaa polun. Tynkä seisoo `MediaItem`in paikalla, joten
        # sen on tarjottava se mitä muunnos lukee.
        def __init__(self, placements, asset_start=0):
            self.placements = placements
            self.asset_start = Fraction(asset_start)
            self.path = ""

    # Kohde alkaa aikajanan hetkellä 0 tiedoston hetkestä 0.
    target = Item([Placement(0, 0, 4)])
    # Lähde on samassa aikajanan kohdassa mutta alkaa tiedostossaan
    # sekunnin myöhemmin.
    source = Item([Placement(0, 1, 4)])

    audio = np.arange(4 * RATE, dtype=np.float64)
    out = mix._aligned(target, source, audio, RATE, 4 * RATE)
    # Aikajanan hetki 0 on lähdetiedoston hetki 1 s.
    assert out[0] == pytest.approx(float(RATE))
    assert out[RATE] == pytest.approx(float(2 * RATE))


def test_the_lag_sums_match_a_full_correlation():
    """Paloittain laskettu korrelaatio on sama luku luvulta.

    Koko ``2n-1`` mittaisen korrelaation laskeminen kahdentuhannen viiveen
    poimimiseksi kaatui pitkiin tiedostoihin: tunnin mikki on 184 miljoonaa
    näytettä, ja siitä täysi korrelaatio on 368 miljoonaa liukulukua. Oire
    oli «vuotopolkua ei saatu ratkaistua» **vain pitkissä osissa** — 20
    minuutin tiedostot menivät läpi, 64 minuutin eivät.

    Optimointi ei saa muuttaa tulosta, joten sitä verrataan siihen mitä se
    korvasi.
    """
    from scipy import signal as sig

    rng = np.random.default_rng(1)
    taps = 2048
    for n in (5000, 300000):
        a = rng.standard_normal(n)
        b = rng.standard_normal(n)
        full = sig.correlate(a, b, "full", method="fft")[n - 1:n - 1 + taps]
        blocked = debleed._lags(a, b, taps)
        scale = max(float(np.abs(full).max()), 1e-12)
        assert np.abs(full - blocked).max() / scale < 1e-12, n


def test_the_lags_cover_the_tail_when_the_signal_runs_out():
    """Lopussa signaali loppuu kesken, ja silloin nollataan eikä lyhennetä.

    Lyhentäminen jätti pitkät viiveet laskematta ja täytti vain viiveen
    nolla — suodin oli silloin yksi luku, ei polku. Tämä osui jokaiseen
    palaan jonka jälkeen aineisto loppui, eli aina viimeiseen.
    """
    rng = np.random.default_rng(5)
    taps = 64
    n = 300
    a = rng.standard_normal(n)
    b = rng.standard_normal(n)
    out = debleed._lags(a, b, taps)
    # Jokainen viive on laskettu, ei vain ensimmäinen.
    assert np.count_nonzero(out) == taps, np.count_nonzero(out)
    suora = np.array([
        float(np.dot(a[k:k + n - k], b[: n - k])) for k in range(taps)
    ])
    assert np.abs(out - suora).max() / max(np.abs(suora).max(), 1e-12) < 1e-12


def _late_room(seconds=150.0, seed=3):
    """Sama kuin ``_room``, mutta heijastus tulee vasta 100 ms:n päässä.

    Mitoitus on tarkoituksellinen: nykyinen suodin on 43 ms, joten tämä
    heijastus on sen ulottumattomissa. Oikealla aineistolla ero on samaa
    luokkaa — koko jaksosta (68,7 min) mitattuna vuotoa lähti 2048 tapilla
    3,92 dB ja 8192 tapilla 5,14 dB.
    """
    from scipy import signal as sig

    rng = np.random.default_rng(seed)
    n = int(RATE * seconds)
    t = np.arange(n) / RATE
    source = rng.normal(size=n) * (np.sin(2 * np.pi * 0.11 * t) > 0.0)
    own = rng.normal(size=n) * (np.sin(2 * np.pi * 0.11 * t) < -0.3)
    leak = np.zeros(int(0.2 * RATE))
    leak[int(0.0052 * RATE)] = 0.30
    leak[int(0.100 * RATE)] = 0.22
    target = own + sig.fftconvolve(source, leak)[:n]
    return target, source, (source != 0) & (own == 0), (own != 0) & (source == 0)


def test_the_filter_reaches_past_the_early_reflections():
    """Suottimen on yllettävä myöhäiseen heijastukseen, ei vain varhaisiin.

    Vuoto ei lopu 43 ms:iin. Mitattuna 100 ms:n heijastuksella vähennys oli
    2048 tapilla 9,19 dB ja 8192 tapilla 10,20 dB; oikealla jaksolla ero oli
    3,92 -> 5,14 dB. Hinta mitattiin samasta 68,7 minuutin tiedostosta:
    ajoaika 33,1 -> 33,5 s ja muisti 10,6 -> 11,3 GB, eli sitä ei ole.
    Kohteen oma puhe säilyi molemmilla korrelaatiolla 0,9999.
    """
    target, source, solo_source, solo_target = _late_room()
    _out, info = debleed.remove(target, source, RATE, solo_source, solo_target)

    assert info["reason"] == ""
    assert info["reduction_db"] > 9.8, (
        f"myöhäinen heijastus jäi: vain {info['reduction_db']:.2f} dB"
    )
    assert info["kept"] > 0.999, "kohteen oma puhe muuttui"


def test_leak_convolution_in_chunks_matches_and_stays_small():
    """Vuodon suodatus koko raidalle yhtenä FFT:nä oli de-bleedin
    muistihuippu (memray, 2026-10-06: 0,7 GB viiden minuutin raidalle).
    Lohkoittain summattuna (overlap-add) tulos on sama."""
    import tracemalloc

    from scipy import signal as sig

    from speechmix import debleed

    rng = np.random.default_rng(11)
    rate = 48000
    source = rng.normal(0, 0.1, rate * 60)
    filt = rng.normal(0, 0.01, debleed.TAPS)
    n = source.size
    want = sig.fftconvolve(source, filt)[:n]
    got = debleed.leak(source, filt, n)
    assert np.max(np.abs(got - want)) < 1e-10

    tracemalloc.start()
    debleed.leak(source, filt, n)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    # Tulos (1×) ja vakio lohkon verran — ei kerrannaista raidan pituudesta.
    # Mitattu 1,85× 60 s:n raidalla, kokonaisena FFT:nä ~6×.
    assert peak < source.nbytes + 32 * 2**20, peak / source.nbytes


def test_both_sums_come_from_one_pass_and_match():
    """Auto- ja ristikorrelaatio yhdellä kierroksella: lähteen FFT kerran,
    ja palat joissa lähde on nollattu (ei soolona) ohitetaan. Mitattu 10
    minuutista, 35 % soolona, 8192 tappia: kaksi ``_lags``-kutsua 2,86 s,
    yhteinen kierros 0,42 s — summat samat 1e-15:n tarkkuudella."""
    from scipy import signal as sig

    rng = np.random.default_rng(4)
    taps = 2048
    n = 400000
    s = rng.standard_normal(n)
    t = rng.standard_normal(n)
    s[100000:250000] = 0.0          # ei soolona: pala ohitetaan
    auto, cross = debleed._lag_pair(t, s, taps)
    for got, a in ((auto, s), (cross, t)):
        full = sig.correlate(a, s, "full", method="fft")[n - 1:n - 1 + taps]
        assert np.abs(full - got).max() / np.abs(full).max() < 1e-12


def test_path_does_not_transform_the_source_twice(monkeypatch):
    target, source, _own, solo_source, _solo_target = _room(seconds=60.0)

    def twice(*_args):
        raise AssertionError("erillinen _lags-kierros")

    monkeypatch.setattr(debleed, "_lags", twice)
    assert np.any(debleed.path(target, source, solo_source))


def test_leak_transforms_the_filter_once(monkeypatch):
    """``fftconvolve`` palaa kohden muunsi 8192 tapin suotimen joka kerta.
    Kerran muunnettuna 10 minuutin raita 0,80 -> 0,49 s, ero 4e-16."""
    from scipy import signal as sig

    def per_piece(*_args, **_kwargs):
        raise AssertionError("suodin muunnettiin palaa kohden")

    rng = np.random.default_rng(2)
    source = rng.normal(0, 0.1, 300000)
    filt = rng.normal(0, 0.01, 4096)
    want = sig.fftconvolve(source, filt)[: source.size]
    monkeypatch.setattr(sig, "fftconvolve", per_piece)
    got = debleed.leak(source, filt, source.size)
    assert np.max(np.abs(got - want)) < 1e-10


def test_remove_holds_few_copies_of_the_track():
    """De-bleed oli rajoittimen keventämisen jälkeen stemin muistihuippu:
    ``remove`` piti maskin float64:nä, molemmat maskatut signaalit ja
    vuodon sekä tuloksen erikseen. Mitattu 5 min: 7,0 × float32-raita.
    Kertolasku totuusarvolla ja vähennys paikallaan antavat samat luvut."""
    import tracemalloc

    target, source, _own, solo_source, solo_target = _room(seconds=180.0)
    target = target.astype(np.float32)
    source = source.astype(np.float32)
    debleed.remove(target[:RATE * 30], source[:RATE * 30], RATE,
                   solo_source[:RATE * 30], solo_target[:RATE * 30])
    tracemalloc.start()
    debleed.remove(target, source, RATE, solo_source, solo_target)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert peak < 5.0 * target.nbytes, peak / target.nbytes


def test_the_kept_correlation_is_pearsons():
    rng = np.random.default_rng(8)
    a = rng.normal(size=5000)
    b = 0.7 * a + rng.normal(size=5000)
    want = float(np.corrcoef(a, b)[0, 1])
    assert debleed._correlation(a.copy(), b.copy()) == pytest.approx(want, abs=1e-12)
