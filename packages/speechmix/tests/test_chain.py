"""Kanavanauha. Ei tiedostoja eikä liitännäisiä — pelkkää signaalia.

Painopiste on niissä kolmessa asiassa jotka voivat rikkoa leikkauksen:
pituus, siirtymä ja taso.
"""

import base64
import time

import numpy as np
import pytest

from autoraffkat.model import AudioSettings
from speechmix import chain

RATE = 48000


def speech_like(seconds=6.0, rate=RATE, level=0.02):
    """Puheenkaltainen signaali: purskeita hiljaisuuden välissä."""
    rng = np.random.default_rng(7)
    n = int(seconds * rate)
    out = rng.standard_normal(n).astype(np.float32) * 0.0005  # pohjakohina
    for start in np.arange(0.5, seconds - 0.5, 1.2):
        i0 = int(start * rate)
        i1 = i0 + int(0.6 * rate)
        t = np.arange(i1 - i0) / rate
        out[i0:i1] += (level * np.sin(2 * np.pi * 180 * t)).astype(np.float32)
    return out[None, :]


def test_chain_never_changes_length():
    """Pituus on synkan koko lupaus."""
    audio = speech_like()
    out, info = chain.process(
        audio, RATE, AudioSettings(declick=True), 0.0, True, -20.0, None
    )
    assert out.shape[1] == audio.shape[1] == info.frames


def test_chain_hits_the_loudness_target():
    """Kompressointi siirtää tasoa, joten korjaus mitataan sen jälkeen."""
    pyln = pytest.importorskip("pyloudnorm")
    out, _ = chain.process(
        speech_like(20.0), RATE, AudioSettings(), 0.0, True, -20.0, None
    )
    measured = pyln.Meter(RATE).integrated_loudness(
        np.asarray(out[0], dtype=np.float64)
    )
    assert measured == pytest.approx(-20.0, abs=0.5)


def test_peak_guard_only_attenuates():
    """Huippukatto ei saa koskaan nostaa tasoa."""
    quiet = np.full((1, 100), 0.1, dtype=np.float32)
    out, trim = chain.peak_guard(quiet, -1.0)
    assert trim == 0.0 and np.array_equal(out, quiet)

    loud = np.full((1, 100), 1.5, dtype=np.float32)
    out, trim = chain.peak_guard(loud, -1.0)
    assert trim < 0
    assert float(np.abs(out).max()) == pytest.approx(10 ** (-1.0 / 20), rel=1e-6)


def test_output_stays_under_the_ceiling():
    """Kova lähde ei saa säröytyä normalisoinnin jälkeen."""
    out, _ = chain.process(
        speech_like(level=0.5), RATE, AudioSettings(), 0.0, True, -14.0, None
    )
    ceiling = 10 ** (chain.CEILING_DB / 20)
    assert float(np.abs(out).max()) <= ceiling + 1e-6


def test_lag_finds_a_known_shift():
    """Siirtymän mittaus on ainoa tapa huomata väärin ilmoitettu viive."""
    a = speech_like()[0]
    assert chain.lag_samples(a, a, RATE) == 0
    shifted = np.concatenate([np.zeros(960, dtype=np.float32), a])[: a.size]
    assert chain.lag_samples(a, shifted, RATE) == pytest.approx(960, abs=48)


def test_lag_is_not_quadratic():
    """Siirtymän mittaus oli kalliimpi kuin koko muu ketju.

    ``np.correlate(..., "full")`` laskee korrelaation suoraan, mikä on
    O(n²): 20 minuutin tiedostolla se kesti mitattuna 132 sekuntia — enemmän
    kuin dxRevive samasta tiedostosta — ja tunnin tiedostolla se olisi
    varttitunti pelkkää tarkistusta. Tässä on viisi minuuttia, jolla suora
    tapa vie kymmeniä sekunteja ja FFT alle sekunnin.
    """
    seconds = 300
    rng = np.random.default_rng(7)
    a = rng.standard_normal(RATE * seconds).astype(np.float32) * 0.2
    shifted = np.concatenate([np.zeros(960, dtype=np.float32), a])[: a.size]
    started = time.perf_counter()
    lag = chain.lag_samples(a, shifted, RATE)
    elapsed = time.perf_counter() - started
    assert lag == pytest.approx(960, abs=48)
    # Mitattu 0,05 s; raja on kahdessa sekunnissa, koska tässä ei mitata
    # nopeutta vaan sitä ettei kertaluokka ole palannut neliölliseksi.
    assert elapsed < 2.0, f"siirtymän mittaus kesti {elapsed:.1f} s"


def _with_transient(freq, amp=0.4, at_s=3.0, seconds=6.0):
    """Tasainen kantoaalto ja yksi 2 ms:n transientti.

    Kantoaalto on tahallaan tasainen: puheenkaltaisen signaalin omat
    iskut ovat itsekin HF-transientteja, eikä testi silloin mittaisi
    tunnistinta vaan testiaineistoa.
    """
    t = np.arange(int(seconds * RATE)) / RATE
    audio = (0.05 * np.sin(2 * np.pi * 200 * t)).astype(np.float32)[None, :]
    at = int(at_s * RATE)
    burst = np.arange(int(0.002 * RATE)) / RATE
    audio[0, at : at + burst.size] += (amp * np.sin(2 * np.pi * freq * burst)).astype(
        np.float32
    )
    return audio, slice(at - 100, at + burst.size + 100)


def test_declick_removes_a_click_but_not_a_plosive():
    """Naksu on korkeilla, plosiivi matalilla — ja vain naksu poistetaan.

    Tämä ero on koko tunnistimen idea: leveäkaistainen tai matala isku on «p»
    tai «t» eikä huulinaksu, eikä sitä saa interpoloida pois puheesta.
    """
    click, window = _with_transient(9000)
    cleaned = chain.declick(click, RATE)
    assert cleaned.shape == click.shape
    assert np.abs(cleaned[0, window]).max() < np.abs(click[0, window]).max()

    plosive, window = _with_transient(120)
    kept = chain.declick(plosive, RATE)
    assert np.abs(kept[0, window]).max() == pytest.approx(
        float(np.abs(plosive[0, window]).max()), rel=1e-6
    )


def test_a_saved_state_is_applied_but_parameters_still_win():
    """Tila ennen parametreja, ja parametri voittaa.

    Tila sisältää liitännäisen kaiken — myös sen mitä parametrit eivät
    julkaise, kuten mallin valinnan, joka on koko syy tälle. Mutta se
    sisältää myös talletetut parametriarvot, ja jos ne jyräisivät
    asetukset, käyttöliittymän liukusäädin lakkaisi vaikuttamasta ilman
    että mikään kertoisi siitä.
    """

    class Fake:
        parameters = {"mix": object()}

        def __init__(self):
            self.applied = []
            self.mix = 50.0

        @property
        def raw_state(self):
            return b"tila"

        @raw_state.setter
        def raw_state(self, value):
            self.applied.append(value)
            self.mix = 99.0  # tila tuo mukanaan oman arvonsa

    plugin = Fake()
    assert chain.apply_state(plugin, base64.b64encode(b"tila").decode())
    assert plugin.applied == [b"tila"]
    chain.apply_parameters(plugin, {"mix": 46.3})
    assert plugin.mix == pytest.approx(46.3), "tila jyräsi asetetun säätimen"


def test_a_state_from_another_plugin_is_ignored_not_fatal():
    """Tila on läpinäkymätön eikä siirry liitännäisestä toiseen.

    Liitännäisen vaihduttua vanha tila on roskaa, mutta parametrit toimivat
    silti — joten kelvoton tila sivuutetaan eikä siitä tehdä virhettä, joka
    estäisi käsittelyn kokonaan.
    """

    class Grumpy:
        parameters: dict = {}

        @property
        def raw_state(self):
            return b""

        @raw_state.setter
        def raw_state(self, value):
            raise RuntimeError("not my state")

    assert chain.apply_state(Grumpy(), base64.b64encode(b"vieras").decode()) is False
    assert chain.apply_state(Grumpy(), "") is False
    assert chain.apply_state(Grumpy(), "ei ole base64!!") is False


def test_declick_does_not_shred_ordinary_speech():
    """Vartio vastakkaiselle virheelle: detektori joka laukeaa kaikesta.

    Kun vertailukohta korjattiin maksimista keskiarvoon, kerroin jäi
    maksimin kertoimeksi. Mitattuna oikealla puheella: 1,8–2,2 % kaikista
    näytteistä korjattiin, 550–640 korjausta sekunnissa, ja signaali muuttui
    −10…−15 dB itseensä nähden. Se meni läpi kaikista testeistä, koska
    yksikään ei kysynyt *montako* naksua löytyi — vain että istutettu naksu
    lähti. Molemmat virheet ovat nyt katettuja.
    """
    rng = np.random.default_rng(7)
    seconds = 4.0
    n = int(RATE * seconds)
    # Puheenkaltaista: harmoninen perusta, sihisevä yläpää, tauot välissä.
    t = np.arange(n) / RATE
    voice = sum(np.sin(2 * np.pi * 110 * k * t) / k for k in range(1, 12))
    voice += 0.3 * rng.normal(size=n) * (np.abs(voice) > 0.5)
    gate = (np.sin(2 * np.pi * 1.5 * t) > -0.3).astype(float)
    audio = (0.2 * voice * gate).astype(np.float32).reshape(1, -1)

    cleaned = chain.declick(audio, RATE)
    touched = np.flatnonzero(cleaned[0] != audio[0])
    groups = 0 if touched.size == 0 else 1 + int((np.diff(touched) > 1).sum())
    assert groups / seconds <= chain.DECLICK_MAX_PER_SECOND, (
        f"{groups / seconds:.0f} korjausta sekunnissa — naksuja on muutama "
        "minuutissa, joten tämä on signaalia"
    )
    change = 10 * np.log10(
        ((cleaned[0] - audio[0]) ** 2).mean() / (audio[0] ** 2).mean() + 1e-30
    )
    assert change < -25.0, f"muutos {change:.1f} dB signaaliin nähden on säröä"


def test_declick_gives_up_rather_than_correcting_everything():
    """Katto pitää, vaikka materiaali olisi pelkkää transienttia.

    Kynnystä nostetaan kunnes löydökset mahtuvat kattoon, ja jos ne eivät
    mahdu, mitään ei korjata. Vaihtoehto on että tunnistin päättää koko
    tiedoston olevan naksua — ja se on tapa rikkoa ääni hiljaa.
    """
    rng = np.random.default_rng(11)
    seconds = 2.0
    n = int(RATE * seconds)
    audio = (0.1 * rng.normal(size=n)).astype(np.float32).reshape(1, -1)
    cleaned = chain.declick(audio, RATE, sensitivity=1.0)
    touched = np.flatnonzero(cleaned[0] != audio[0])
    groups = 0 if touched.size == 0 else 1 + int((np.diff(touched) > 1).sum())
    assert groups / seconds <= chain.DECLICK_MAX_PER_SECOND


def test_declick_would_be_dead_with_a_maximum_reference():
    """Vartio automixerista peritylle virheelle.

    Alkuperäinen vertasi paikalliseen maksimiin, vaikka kommentti puhui
    keskiarvosta. Naksu on oman ympäristönsä maksimi, joten ehto ei voinut
    täyttyä koskaan. Jos vertailukohta joskus palautuu maksimiksi, tämä
    kaatuu.
    """
    click, window = _with_transient(9000)
    assert not np.allclose(
        chain.declick(click, RATE)[0, window], click[0, window], atol=1e-6
    )


def test_a_plugin_that_changes_length_is_refused():
    """Väärin käyttäytyvä liitännäinen ei saa päätyä vientiin."""

    class Truncating:
        def reset(self):
            pass

        def process(self, audio, rate, reset=True):
            return audio[:, :-4641]  # dxReviven mitattu viive

    with pytest.raises(chain.ChainError, match="changed the length"):
        chain.process(
            speech_like(), RATE, AudioSettings(), 0.0, True, -20.0, Truncating()
        )


def test_room_tone_is_not_compressed():
    """Tilaääni saa vain tason: kompressoitu tilaääni pumppaa."""
    audio = speech_like(level=0.3)
    out, _ = chain.process(
        audio, RATE, AudioSettings(high_pass_hz=0), 0.0, False, None, None
    )
    # Ilman tavoitetta ja ilman kompressointia signaali on muuttumaton.
    assert np.allclose(out, audio, atol=1e-6)


def test_missing_plugin_is_a_readable_error():
    with pytest.raises(chain.ChainError, match="not found"):
        chain.load_plugin("/ei/ole/mitaan.vst3")
    assert chain.load_plugin("") is None


class _Param:
    """pedalboardin säätimen olennaiset osat: nimi, tyyppi ja rajat."""

    def __init__(self, name, kind=float, span=(-24.0, 24.0, 0.1), choices=()):
        self.name = name
        self.type = kind
        self.range = span
        self.valid_values = list(choices)
        self.units = None


class _Plugin:
    """Liitännäinen joka hyväksyy vain omat säätimensä ja omat rajansa.

    Oikea pedalboardin olio ottaa vastaan minkä tahansa attribuutin, joten
    tuntematon nimi menisi läpi hiljaa. Se on juuri se mitä
    ``apply_parameters`` estää, ja siksi tämä vale on tiukempi kuin oikea.
    """

    def __init__(self):
        self.parameters = {
            "bypass": _Param("Bypass", bool, (False, True, 1)),
            "input_gain": _Param("Input Gain"),
            "mode": _Param("Mode", str, None, ("Voice", "Music")),
        }
        self.values = {"bypass": False, "input_gain": 0.0, "mode": "Voice"}

    def __setattr__(self, name, value):
        if name in ("parameters", "values"):
            return object.__setattr__(self, name, value)
        if name not in self.parameters:
            return object.__setattr__(self, name, value)
        span = self.parameters[name].range
        if (
            span
            and self.parameters[name].type is float
            and not (span[0] <= value <= span[1])
        ):
            raise ValueError("out of range")
        self.values[name] = value
        return None

    def __getattr__(self, name):
        try:
            return object.__getattribute__(self, "values")[name]
        except KeyError:
            raise AttributeError(name) from None


def test_plugin_parameters_are_set_in_the_plugins_own_units():
    """``input_gain = 3.0`` on kolme desibeliä, ei 0–1-raaka."""
    plugin = _Plugin()
    assert chain.apply_parameters(plugin, {"input_gain": 3.0, "bypass": True}) == []
    assert plugin.values["input_gain"] == 3.0 and plugin.values["bypass"] is True


def test_unknown_parameter_is_skipped_not_written():
    """Asetukset periytyvät jaksosta toiseen, ja liitännäinen voi vaihtua.

    Väärä nimi ei saa kaataa käsittelyä eikä päätyä liitännäiselle: oikea
    pedalboardin olio ottaisi sen vastaan tavallisena attribuuttina, jolloin
    asetus näyttäisi menneen perille eikä vaikuttaisi mihinkään.
    """
    plugin = _Plugin()
    skipped = chain.apply_parameters(plugin, {"eiOle": 1.0, "input_gain": 6.0})
    assert skipped == ["eiOle"]
    assert plugin.values == {"bypass": False, "input_gain": 6.0, "mode": "Voice"}


def test_out_of_range_parameter_is_skipped_not_raised():
    """Liitännäisen rajat ovat sen omat, eikä niitä tiedetä säätökierroksella."""
    plugin = _Plugin()
    assert chain.apply_parameters(plugin, {"input_gain": 999.0}) == ["input_gain"]
    assert plugin.values["input_gain"] == 0.0


def test_parameter_specs_describe_every_kind(tmp_path, monkeypatch):
    """Käyttöliittymä piirtää tyypin mukaan: ruutu, valikko vai liuku."""
    fake = tmp_path / "Vale.vst3"
    fake.mkdir()
    monkeypatch.setattr(chain, "_SPECS", {})
    monkeypatch.setattr(chain, "load_plugin", lambda path, params=None: _Plugin())
    specs, total = chain.parameter_specs(str(fake))
    assert total == 3
    kinds = {s["name"]: s for s in specs}
    assert kinds["bypass"]["type"] == "bool" and kinds["bypass"]["value"] is False
    assert kinds["mode"]["choices"] == ["Voice", "Music"]
    gain = kinds["input_gain"]
    assert (gain["min"], gain["max"], gain["step"]) == (-24.0, 24.0, 0.1)
    assert gain["value"] == 0.0


def test_too_many_parameters_are_cut_and_the_cut_is_reported(tmp_path, monkeypatch):
    """Syntikassa säätimiä on tuhansia. Katkaisu ei saa olla hiljainen."""

    class Many(_Plugin):
        def __init__(self):
            super().__init__()
            self.parameters = {
                f"p{i}": _Param(f"P {i}") for i in range(chain.MAX_PARAMS + 5)
            }
            self.values = dict.fromkeys(self.parameters, 0.0)

    fake = tmp_path / "Iso.vst3"
    fake.mkdir()
    monkeypatch.setattr(chain, "_SPECS", {})
    monkeypatch.setattr(chain, "load_plugin", lambda path, params=None: Many())
    specs, total = chain.parameter_specs(str(fake))
    assert len(specs) == chain.MAX_PARAMS
    assert total == chain.MAX_PARAMS + 5


class _Echo:
    """Liitännäinen joka merkitsee mitä sille annettiin.

    Palauttaa syötteen sellaisenaan mutta kirjaa palan pituuden, jotta
    testi näkee että pilkkominen tapahtui — ja että jokainen pala meni
    omalle instanssilleen.
    """

    def __init__(self):
        self.calls = []

    def process(self, audio, rate, reset=True):
        assert reset is True  # paloissa syöttäminen lyhentäisi tuloksen
        self.calls.append(audio.shape[1])
        return audio * 2.0


def test_parallel_pieces_keep_the_length_and_the_content():
    """Rinnakkaiset palat eivät saa muuttaa pituutta eivätkä sisältöä.

    Pituus on se sääntö jonka varassa koko vienti on: käsitelty tiedosto
    viitataan samoilla ajoilla kuin alkuperäinen.
    """
    rate = 48000
    frames = int(rate * chain.PIECE_MIN * 4)
    audio = np.linspace(-0.5, 0.5, frames, dtype=np.float32).reshape(1, -1)

    pool = [_Echo() for _ in range(4)]
    out = chain.apply_plugin(pool, audio, rate)
    assert out.shape == audio.shape
    assert np.allclose(out, audio * 2.0)

    # Jokainen instanssi sai oman palansa, eikä yksikään koko tiedostoa.
    used = [p.calls for p in pool]
    assert all(len(c) == 1 for c in used)
    assert all(c[0] < frames for c in used)
    # Marginaali on mukana jokaisessa saumassa, molemmin puolin. Saumat
    # siirtyvät hiljaiseen kohtaan (``_piece_edges``), joten palan pituus ei
    # ole neljännes — mutta pituuksien summa on tiedosto ja marginaalit.
    margin = int(chain.PIECE_MARGIN * rate)
    assert sum(c[0] for c in used) == frames + 2 * margin * (len(pool) - 1)


def test_a_short_file_is_not_cut_into_pieces():
    """Marginaalit söisivät hyödyn: lyhyt tiedosto ajetaan yhtenä."""
    rate = 48000
    audio = np.zeros((1, int(rate * chain.PIECE_MIN / 2)), dtype=np.float32)
    pool = [_Echo() for _ in range(4)]
    chain.apply_plugin(pool, audio, rate)
    assert [len(p.calls) for p in pool] == [1, 0, 0, 0]


def test_one_plugin_is_still_run_whole():
    """Ilman rinnakkaisuutta tulos on tarkalleen se minkä liitännäinen antaa."""
    rate = 48000
    audio = np.zeros((1, int(rate * chain.PIECE_MIN * 4)), dtype=np.float32)
    one = _Echo()
    chain.apply_plugin(one, audio, rate)
    assert one.calls == [audio.shape[1]]
    assert chain.apply_plugin(None, audio, rate) is audio


def test_worker_count_follows_the_machine_and_the_user(monkeypatch):
    """Palojen määrä on koneen ytimiä, ei tähän kirjoitettu luku.

    Kahdeksan ytimen kannettava ja kahdenkymmenen ytimen työasema ovat eri
    koneita. Osa ytimistä jää käyttöliittymälle: käsittely on taustatyö,
    jonka aikana konetta käytetään muuhun.
    """
    monkeypatch.setattr(chain.os, "cpu_count", lambda: 8)
    assert chain.worker_count() == 6
    monkeypatch.setattr(chain.os, "cpu_count", lambda: 24)
    assert chain.worker_count() == 18

    # Käyttäjän luku voittaa, mutta ei ytimien yli: useampi pala ei ole
    # nopeampi, vain lyhyempi ja muistisyöpömpi.
    assert chain.worker_count(4) == 4
    assert chain.worker_count(99) == 24
    # Yksi pala tarkoittaa yhtä ajoa: silloin tulos on tarkalleen se minkä
    # liitännäinen antaa kokonaisesta tiedostosta.
    assert chain.worker_count(1) == 1

    # Yhden ytimen koneella on silti yksi työ, ei nolla.
    monkeypatch.setattr(chain.os, "cpu_count", lambda: 1)
    assert chain.worker_count() == 1


def test_every_compressor_stage_actually_engages():
    """Kolme rajattua vaihetta, joista yksi ei laukennut koskaan.

    Kolmannen kynnys oli ``+4 dB`` toisen yläpuolella, ja se ajetaan toisen
    jälkeen — toinen on siis jo vetänyt kaiken oman kynnyksensä alle, joten
    neljä desibeliä sen yläpuolella ei ylity millään. Mitattuna kolmella
    minuutilla oikeaa puhetta vaiheen vahvistuksen hajonta oli 0,00 dB
    jokaisella tavoitteella -14…-18: ketju lupasi kolme vaihetta ja ajoi
    kaksi, ja loput huipuista jäivät rajoittimelle.

    Kuollut vaihe ei kaada mitään eikä näy missään lokissa — tämä testi on
    ainoa paikka joka sen kertoo.
    """
    rate = RATE
    # Tasavoimakkaat purskeet eivät kelpaa: kynnykset ovat absoluuttisia ja
    # tulevat normalisoinnin jälkeen, joten signaali jonka jokainen jakso on
    # yhtä kova asettuu kokonaan kynnysten alle eikä testi mittaisi mitään.
    # Puheessa kovat kohdat ovat selvästi kokonaisäänekkyyden yläpuolella, ja
    # juuri ne kynnykset ylittävät.
    rng = np.random.default_rng(7)
    n = int(12.0 * rate)
    signal = rng.standard_normal(n).astype(np.float32) * 0.0005
    levels = [0.05, 0.5, 0.12, 0.9, 0.2, 1.0, 0.08, 0.7, 0.3, 0.6]
    for index, start in enumerate(np.arange(0.5, 11.0, 1.1)):
        i0 = int(start * rate)
        i1 = i0 + int(0.7 * rate)
        t = np.arange(i1 - i0) / rate
        level = levels[index % len(levels)]
        signal[i0:i1] += (
            level * np.sin(2 * np.pi * 180 * t) * (1 + 0.5 * np.sin(2 * np.pi * 3 * t))
        ).astype(np.float32)
    audio = signal[None, :]
    settings = AudioSettings(target_lufs=-16.0)
    offset = -16.0 - chain.THRESHOLD_REFERENCE_LUFS
    # Kynnykset ovat absoluuttisia ja tulevat vasta normalisoinnin jälkeen,
    # joten testisignaali on vietävä samaan tasoon kuin ketjussa.
    measured = chain.loudness(audio.mean(axis=0), rate)
    audio = audio * 10.0 ** ((-16.0 - measured) / 20.0)

    stages = [
        ("monikaista", lambda x: chain.multiband(
            x, rate, settings.peak_threshold_db + offset, chain.PEAK_RATIO,
            chain.MAX_GR_DB, chain.PEAK_ATTACK_MS, chain.PEAK_RELEASE_MS)),
        ("tasaus 1", lambda x: chain.compress(
            x, rate, settings.leveler_threshold_db + offset, chain.LEVEL_RATIO,
            chain.MAX_GR_DB, chain.LEVEL_ATTACK_MS, chain.LEVEL_RELEASE_MS)),
        ("tasaus 2", lambda x: chain.compress(
            x, rate, settings.leveler_threshold_db + offset - 4.0,
            chain.LEVEL_RATIO, chain.MAX_GR_DB,
            chain.LEVEL_ATTACK_MS * 4, chain.LEVEL_RELEASE_MS * 2)),
    ]
    running = audio
    for name, run in stages:
        out = run(running)
        # Vaimennus desibeleinä: nolla tarkoittaa ettei vaihe koskenut mihinkään.
        gr = 20.0 * np.log10(
            max(float(np.abs(out).max()), 1e-9) / max(float(np.abs(running).max()), 1e-9)
        )
        moved = float(np.abs(out - running).max())
        assert moved > 1e-4, f"{name} ei tehnyt mitään"
        assert gr <= 0.01, f"{name} nosti tasoa {gr:.2f} dB"
        running = out


def test_the_third_stage_sits_below_the_second():
    """Sama vika suoraan kynnyksissä: järjestys on osa ketjun rakennetta.

    Käyttäytymistesti kertoo että vaihe laukeaa; tämä kertoo *miksi*, jotta
    merkin vaihtaminen takaisin ei mene läpi vahingossa.
    """
    settings = AudioSettings(target_lufs=-16.0)
    offset = -16.0 - chain.THRESHOLD_REFERENCE_LUFS
    toinen = settings.leveler_threshold_db + offset
    kolmas = settings.leveler_threshold_db + offset - 4.0
    assert kolmas < toinen


def test_the_rider_does_nothing_without_a_speech_mask():
    """Signaalista pääteltynä puolet «puheesta» on toisen vuotoa.

    Mitattuna Nymanin raidalla tason heuristiikka piti puheena 74 %
    lohkoista, kun hänen omaa puhettaan oli 53 %, ja päällekkäin ne osuivat
    vain 38 %:ssa. Kuljettaja nosti siis vuotoa: pohjakohina nousi 3,5 dB
    ja tason hajonta kasvoi 2,88:sta 3,37:ään.

    Heuristiikka on siis huonompi kuin ei mitään, ja hiljainen huononnus on
    tämän projektin tyypillisin vika. Ilman maskia ei kuljeteta.
    """
    audio = speech_like(seconds=8.0, level=0.3)
    same = chain.ride(audio.copy(), RATE)
    assert np.array_equal(same, audio)
    gain, _block = chain.rider_gain(audio, RATE)
    assert not np.any(gain)


def test_the_rider_returns_to_unity_outside_its_speaker_s_speech():
    """Pitäminen kantaisi noston toisen puhujan vuoron päälle.

    Yhden mikin kuljettaja pitää vahvistuksen tauon yli, ja se on siellä
    oikein. Kahden mikin nauhoituksessa tauko on **toisen puhetta**, ja
    pidetty nosto osuu suoraan vuotoon: mitattuna erottelu oman puheen ja
    vuodon välillä putosi 19,1 dB:stä 14,8:aan. Nollaan palautettuna se
    säilyi 18,7:ssä.
    """
    rate = RATE
    block = max(1, int(chain.RIDER_BLOCK_S * rate))
    # Puhetta alussa, toisen vuoro lopussa.
    audio = speech_like(seconds=12.0, level=0.05)
    count = audio.shape[1] // block
    speech = np.zeros(count, dtype=bool)
    speech[: count // 2] = True
    gain, _ = chain.rider_gain(audio, rate, speech)
    assert np.any(gain[: count // 2]), "omalla puheella ei kuljetettu"
    # Loppupuoli palaa nollaan; liuku on hidas, joten katsotaan viimeisiä.
    assert abs(float(gain[-1])) < 0.5, float(gain[-1])


def test_the_bands_sum_back_to_the_original():
    """Jako on vähennyslasku, joten rekonstruktio on tarkka.

    Tavallinen kaistanpäästöpankki vuotaa juuri risteyskohdissa, ja se
    kuuluu kampasuodatuksena. Tämä ominaisuus on `multiband`in ehto: jos
    kaistat eivät summaudu takaisin, kompressoimatonkin ajo värittäisi
    äänen. Testi tuli automixerin `test_multiband_summation`ista, jossa se
    testasi automixerin omaa kopiota tästä jaosta.
    """
    rate = 44100
    rng = np.random.default_rng(20260827)
    audio = rng.normal(0, 0.1, int(rate * 0.5)).astype(np.float32)[None, :]

    parts = chain.split_bands(audio, rate)

    assert len(parts) == 3
    np.testing.assert_allclose(sum(parts), audio, atol=1e-6)


def _spiky(seconds=20.0, rate=RATE):
    """Puhetta jossa on yksittäisiä huippuja: iso crest, kuten oikea mikki.

    Oikealla materiaalilla mitattu crest on 37–41 dB. Tasainen siniburst ei
    kelpaa tähän: sen crest on kolme desibeliä, eikä rajoittimella ole silloin
    mitään tehtävää — eli testi olisi vihreä myös rikkinäisellä ketjulla.
    """
    out = speech_like(seconds, rate)[0]
    for at in np.arange(1.0, seconds - 1.0, 2.5):
        i = int(at * rate)
        out[i : i + 40] += np.linspace(0.30, 0.0, 40).astype(np.float32)
    return out[None, :]


def _crest_db(audio):
    mono = np.asarray(audio).mean(axis=0)
    peak = 20 * np.log10(float(np.abs(mono).max()) + 1e-12)
    rms = 20 * np.log10(float(np.sqrt(np.mean(mono**2))) + 1e-12)
    return peak - rms


def test_the_chain_reports_what_the_limiter_did():
    """Rajoittimen työ ja ylipakkaus näkyviin, koska ne olivat näkymättömiä.

    ``limiter()`` on aina palauttanut suurimman vaimennuksensa, ja
    ``process`` heitti sen menemään kahdesti (``audio, _ = limiter(...)``).
    ``peak_to_short_term`` ja ``PSR_FLOOR_LU`` ovat olleet kirjoitettuina
    siitä asti kun ketju sai rajoittimen, eikä niitä kutsunut mikään.

    Ne ovat juuri se mikä puuttui: mitattuna oikealla mikillä crest putosi
    37,4 -> 12,8 dB, siitä 15,4 yhdessä rajoitinvaiheessa, eikä yksikään
    lukema kertonut siitä mitään. Kelvollinen tiedosto, oikea mitta, väärä
    ääni — tämän projektin tavallisin vikaluokka.
    """
    out, info = chain.process(_spiky(), RATE, AudioSettings(), 0.0, True, -14.0, None)

    assert info.limiter_db < 0.0, "rajoitin teki työtä jota ei kirjattu"
    assert not np.isnan(info.psr_lu), "ylipakkauksen mittaria ei ajettu"
    assert info.psr_lu == pytest.approx(chain.peak_to_short_term(out, RATE), abs=0.01)
    assert isinstance(info.reached_target, bool)


def test_room_tone_reports_no_limiting():
    """Tilaääntä ei rajoiteta, joten lukemat ovat nollia eivätkä roskaa."""
    _, info = chain.process(
        speech_like(6.0), RATE, AudioSettings(), 0.0, False, -20.0, None
    )
    assert info.limiter_db == 0.0
    assert info.reached_target is True
    assert np.isnan(info.psr_lu)


def test_a_reachable_target_is_still_reached():
    """``reached_target`` on tosi silloin kun tavoite tosiaan osui."""
    pyln = pytest.importorskip("pyloudnorm")
    out, info = chain.process(
        speech_like(20.0), RATE, AudioSettings(), 0.0, True, -20.0, None
    )
    measured = pyln.Meter(RATE).integrated_loudness(
        np.asarray(out[0], dtype=np.float64)
    )
    assert measured == pytest.approx(-20.0, abs=0.5)
    assert info.reached_target is True


def test_the_budget_is_on_by_default():
    """Rajoittimen raja on oletus, ei valinnainen lisä.

    Se oli vuosi kirjoitettuna ja nollassa, eli pois päältä, ja ketjun ainoa
    rajaton vaihe pysyi rajattomana. Mitattuna oikealla puheella (crest 25,4
    dB, -26,2 LUFS) tavoitteella -15,8: rajoitin vei crestin 15,4:ään ja
    teki -9,6 dB työtä, ja tulos kuulosti säröiseltä. Huiput ovat
    yksittäisiä aallonharjoja — yli 0 dBFS meni 1005 tapahtumaa, mediaani
    0,15 ms, 0,19 % näytteistä — joten kompressorit eivät niitä näe ja
    rajoitin tekee kaiken yksin.

    Kuunneltuna samalla äänekkyydellä: crest 15,4 huono, 18,5 hyvä. Budjetti
    kuuden desibelin kohdalla antaa 18,5 ja jättää tason 3 dB tavoitteesta,
    ja se on oikea valinta: taso on korjattavissa yhdellä liu'ulla,
    tiivistetty puhe ei.
    """
    audio = _spiky()
    out, info = chain.process(audio, RATE, AudioSettings(), 0.0, True, -14.0, None)
    assert chain.LIMITER_BUDGET_DB > 0.0, "budjetti on pois päältä"
    assert chain.sustained_reduction_db(out, RATE) <= chain.LIMITER_BUDGET_DB + 0.5
    assert info.reached_target is False, "tason jäämistä ei kerrottu"


def test_the_budget_moves_the_excess_into_level_not_compression():
    """Budjetti pitää crestin ja antaa tason periksi.

    Stemi jonka crest on 32 dB ei mahdu -14 LUFS:iin: huiput osuisivat
    +18 dBFS:ään. Jompikumpi antaa periksi, ja taso on se joka on
    korjattavissa yhdellä liu'ulla — summan katosta huolehtii silti
    `programme.shared_gain`, joten stemin ei tarvitse olla kattoa vasten.
    """
    audio = _spiky()
    loose = AudioSettings()
    loose.limiter_budget_db = 6.0
    # Rajaton haara on nyt se joka on pyydettävä erikseen: budjetti on
    # oletuksena päällä, ks. test_the_budget_is_on_by_default.
    unbounded = AudioSettings()
    unbounded.limiter_budget_db = 0.0
    tight, _ = chain.process(_spiky(), RATE, unbounded, 0.0, True, -14.0, None)
    kept, info = chain.process(audio, RATE, loose, 0.0, True, -14.0, None)

    assert _crest_db(kept) > _crest_db(tight) + 6.0, (
        _crest_db(kept), _crest_db(tight)
    )
    assert info.reached_target is False, "tason jäämistä ei kerrottu"
    assert chain.sustained_reduction_db(kept, RATE) <= 6.5


def test_sustained_reduction_reads_the_distribution_not_the_extreme():
    """Prosenttipiste, ei minimi — ja se on aina minimin sisäpuolella.

    Käyrän minimi on **yhden näytteen** vaatimus. Koko tiedoston
    vaimentaminen sen mukaan on se staattinen vaimennus jonka rajoitin
    korvasi: mitattuna 9–12 dB, ja se teki puhujien tasapainosta
    sattumanvaraisen. Ero on oikealla materiaalilla iso ja puhujakohtainen —
    minimi 22,1 dB vs. promillepiste 14,0 (wancke), 28,0 vs. 9,9 (nyman) —
    eli juuri se osa jota minimi ei kerro.
    """
    audio = _spiky(30.0) * 40.0
    worst = -20 * np.log10(max(float(chain.limiter_gain(audio, RATE).min()), 1e-9))
    tail = chain.sustained_reduction_db(audio, RATE, percentile=0.1)
    body = chain.sustained_reduction_db(audio, RATE, percentile=2.0)
    assert 0.0 <= body <= tail <= worst + 1e-9, (body, tail, worst)
    assert body < worst - 3.0, "prosenttipiste seurasi yksittäistä huippua"


def test_the_rider_range_is_a_setting_not_a_constant():
    """Kuljettajan katto riippuu materiaalista, ei ketjusta.

    Mitattuna 77 minuutin jaksolla: puheenvuoro kestää mediaanissa 36 s ja
    **päättyy 7,2 dB hiljaisempana kuin alkaa** (Nyman; Wancke 2,6 dB).
    Nymanin vuoroista 59 % laskee yli kuusi desibeliä, eli kuljettaja on
    katossaan suurimman osan hänen puheajastaan — se on juuri se kaari jota
    varten kuljettaja on olemassa, ja se jää puoliksi ajamatta.

    Katto on silti tarpeen: kuljettaja nostaa vuoron loppua ja sen mukana
    huoneen. Siksi luku on säädin eikä uusi vakio.
    """
    rate = RATE
    rng = np.random.default_rng(5)
    n = 40 * rate
    # Puheenvuoro joka hiipuu 10 dB matkan varrella.
    ramp = 10 ** (np.linspace(0.0, -10.0, n) / 20.0)
    audio = (rng.standard_normal(n).astype(np.float32) * 0.05 * ramp)[None, :]
    speaking = np.ones(n // int(chain.RIDER_BLOCK_S * rate), dtype=bool)

    # `ride` muokkaa taulukkoa paikan päällä, joten kopiot: samalla
    # taulukolla toinen ajo kuljettaisi jo kuljetettua signaalia.
    tight = chain.ride(audio.copy(), rate, speaking, max_db=3.0)
    loose = chain.ride(audio.copy(), rate, speaking, max_db=12.0)

    def slope(a):
        m = np.abs(a[0])
        head = 20 * np.log10(np.mean(m[: 5 * rate]) + 1e-12)
        tail = 20 * np.log10(np.mean(m[-5 * rate :]) + 1e-12)
        return head - tail

    assert slope(loose) < slope(tight) - 2.0, (slope(tight), slope(loose))
    assert slope(audio) > slope(tight), "kuljettaja ei tehnyt mitään"
def test_apply_plugin_checks_the_length_of_a_single_instance_too():
    """Pituusvartio kuuluu ``apply_plugin``iin, ei vain koko ketjuun.

    Paloitellulla ajolla jokainen pala tarkistetaan, mutta yhden
    instanssin haara palautti liitännäisen tuloksen sellaisenaan: vartio
    oli vasta ``chain.process``issa. Isäntä joka ajaa liitännäisen omassa
    ketjussaan — automixerin ``ExternalPluginProcessor`` on tarkalleen se —
    ei kulje ``process``in kautta, joten se sai lyhentyneen signaalin
    hiljaa. Se on tämän työkalun se yksi asia jota ei sallita, eikä sen
    saa riippua siitä kuka funktion kutsuu.
    """

    class Truncating:
        def process(self, audio, rate, reset=True):
            return audio[:, :-4641]  # dxReviven mitattu viive

    audio = speech_like()
    with pytest.raises(chain.ChainError, match="changed the length"):
        chain.apply_plugin(Truncating(), audio, RATE)


def test_apply_plugin_resets_the_plugin_between_calls():
    """``reset=True`` on osa sopimusta, ei kutsujan muistettava tapa.

    Ilman nollausta liitännäisen tila jatkuu kutsusta toiseen, ja peräkkäin
    käsitellyt raidat kuulostavat eriltä sen mukaan mikä niitä edelsi.
    """
    seen: list[bool] = []

    class Noting:
        def process(self, audio, rate, reset=False):
            seen.append(reset)
            return audio

    chain.apply_plugin(Noting(), speech_like(), RATE)
    assert seen == [True]


def test_apply_plugin_checks_the_length_from_a_pool_of_one_too():
    """Sama vartio myös varannon yhden palan haarassa.

    Varanto putoaa yhteen palaan aina kun tiedosto on ``PIECE_MIN``iä
    lyhyempi tai kun käyttäjä on valinnut yhden työntekijän — eli
    tavallisessa ajossa, ei reunatapauksessa. Pituus tarkistettiin
    paloittaisessa haarassa mutta ei tässä, ja ero olisi ollut juuri se
    että lyhyt tiedosto pääsee läpi ja pitkä ei.
    """

    class Truncating:
        def process(self, audio, rate, reset=True):
            return audio[:, :-4641]

    pool = chain.PluginPool.__new__(chain.PluginPool)
    pool.workers = 1
    pool.instances = [Truncating()]

    with pytest.raises(chain.ChainError, match="changed the length"):
        chain.apply_plugin(pool, speech_like(), RATE)


def _band_db(audio, lo, hi, rate=RATE):
    """Kaistan teho desibeleinä, mono."""
    from scipy import signal as sp

    mono = np.asarray(audio, dtype=np.float64).mean(axis=0)
    f, p = sp.welch(mono, rate, nperseg=8192)
    band = (f >= lo) & (f < hi)
    return 10.0 * np.log10(float(p[band].sum()) + 1e-30)


def _shape(before, after):
    """Kaistojen muutos suhteessa 1 kHz:iin, dB: tasoero pois."""
    bands = {"body": (220, 280), "box": (360, 450), "presence": (5000, 10000)}
    ref = _band_db(after, 900, 1100) - _band_db(before, 900, 1100)
    return {
        k: _band_db(after, lo, hi) - _band_db(before, lo, hi) - ref
        for k, (lo, hi) in bands.items()
    }


def _noise_speech(seconds=12.0, rate=RATE):
    """Kohinapurskeita eri tasoilla: kompressorit tekevät työtä.

    Kohina on alipäästetty puheen tapaan, −6 dB/okt 500 Hz:stä. Valkoisessa
    kohinassa yläpäätä on niin paljon, että sihinänpoisto painaa 5–10 kHz:ä
    mitattuna −5 dB, eikä testi silloin mittaisi sävyä vaan sihinänpoistoa.
    """
    from scipy import signal as sp

    rng = np.random.default_rng(11)
    n = int(seconds * rate)
    out = rng.standard_normal(n) * 0.0005
    levels = [0.05, 0.3, 0.1, 0.5, 0.2, 0.4, 0.08, 0.35]
    for index, start in enumerate(np.arange(0.5, seconds - 1.0, 1.3)):
        i0, i1 = int(start * rate), int((start + 0.8) * rate)
        out[i0:i1] += rng.standard_normal(i1 - i0) * levels[index % len(levels)]
    out = sp.lfilter(*sp.butter(1, 500.0, fs=rate), out)
    return out.astype(np.float32)[None, :]


def test_the_tone_shape_survives_the_whole_chain(monkeypatch):
    """Sävy on ketjun ominaisuus, ja sen on selvittävä kompressoreista.

    Käsin tehdyn Live-ketjun rinnalla koodin tulos oli dynamiikaltaan sama
    mutta sävyltään eri (SHARED-AUDIO.md §3.10): 160–250 Hz −2…−3 dB,
    400 Hz +1,7 dB ja 3–10 kHz −3,5…−4,6 dB. Ero tuli busin EQ:sta.

    Mitataan koko ``process``in läpi eikä suodinta erikseen, koska paikalla
    on väliä: sihinänpoiston edellä ajetusta +1,5 dB:n hyllystä jäi tällä
    signaalilla 1,18 dB, sen jälkeen ajetusta 1,43. Raja 0,9 erottaa ne.
    Vertailukohta on sama ajo sävy nollattuna, joten testi näkee vain sävyn
    osuuden.
    """
    audio = _noise_speech()
    out, _ = chain.process(audio, RATE, AudioSettings(), 0.0, True, -20.0, None)
    for name in ("TONE_BODY_DB", "TONE_BOX_DB", "TONE_PRESENCE_DB"):
        monkeypatch.setattr(chain, name, 0.0)
    flat, _ = chain.process(audio, RATE, AudioSettings(), 0.0, True, -20.0, None)
    monkeypatch.undo()
    shape = _shape(flat, out)
    assert shape["body"] >= 0.5 * chain.TONE_BODY_DB, shape
    assert shape["box"] <= 0.5 * chain.TONE_BOX_DB, shape
    assert shape["presence"] >= 0.9 * chain.TONE_PRESENCE_DB, shape


def test_room_tone_gets_no_tone_shaping():
    """Sävy on puheen asia: tilaääni saa vain ylipäästön.

    Ylipäästö 80 Hz vie 250 Hz:stä mitattuna −0,4 dB, joten raja on 0,5
    eikä nolla; sävyn nosto olisi +1,5 dB.
    """
    audio = _noise_speech()
    out, _ = chain.process(audio, RATE, AudioSettings(), 0.0, False, -20.0, None)
    shape = _shape(audio, out)
    assert all(abs(v) < 0.5 for v in shape.values()), shape


def test_the_chain_gives_up_level_before_it_gives_up_crest():
    """Vartija on siinä mitä korva kuuli, ei siinä mitä rajoitin teki.

    Rajoittimen budjetti mittaa **jatkuvaa** vaimennusta, ja se jäi tällä
    materiaalilla nollaan: mitattuna oikealla puhujalla rajoitin teki
    -5,54 dB piikkeinä, budjetin mittari luki 0,00 dB eikä vartija
    herännyt — ja crest päätyi 14,9:ään. Kuunneltuna samalla äänekkyydellä
    crest 15,4 oli huono ja 18,5 hyvä, eli korva reagoi lopputulokseen eikä
    yhteenkään vaiheeseen.

    Taso ostaa crestiä lähes yksi yhteen: mitattuna tavoitteen lasku
    -15,8 -> -17,8 -> -19,8 nosti crestiä 14,9 -> 16,9 -> 18,9, joten
    periksi antaminen todella korjaa eikä vain hiljennä.
    """
    audio = _noise_speech(20.0)
    out, info = chain.process(audio, RATE, AudioSettings(), 0.0, True, -14.0, None)

    assert info.psr_lu >= chain.PSR_GUARD_LU - 0.5, (
        f"PSR jäi {info.psr_lu:.2f}, raja {chain.PSR_GUARD_LU}"
    )
    assert info.reached_target is False, "tason jäämistä ei kerrottu"
    assert info.backed_off_db < 0.0, "tasosta ei otettu mitään"
    measured = chain.loudness(out.mean(axis=0), RATE)
    assert measured < -14.0, measured


def _needed_gain_whole(audio, ceiling_db):
    """Vanha toteutus vertailuksi: koko signaali ylinäytteistetään kerralla."""
    from scipy import signal as _sig

    ceiling = 10.0 ** (ceiling_db / 20.0)
    up = chain.LIMITER_OVERSAMPLE
    dense = _sig.resample_poly(audio, up, 1, axis=-1)
    dense_gain = np.minimum(1.0, ceiling / np.maximum(np.abs(dense).max(axis=0), 1e-9))
    usable = (dense_gain.shape[0] // up) * up
    return dense_gain[:usable].reshape(-1, up).min(axis=1)[: audio.shape[1]]


def test_true_peak_gain_in_chunks_matches_the_whole_signal(monkeypatch):
    # Prosessorin polku: GPU:lla on oma vertailunsa (float32).
    monkeypatch.setenv("SPEECHMIX_NO_GPU", "1")
    rng = np.random.default_rng(3)
    audio = rng.normal(0, 0.4, (2, RATE * 7 + 123))
    want = _needed_gain_whole(audio, chain.CEILING_DB)
    got = chain._needed_gain(audio, chain.CEILING_DB)
    assert got.shape == (audio.shape[1],)
    assert np.max(np.abs(got[: want.size] - want)) < 1e-9


def test_true_peak_gain_memory_does_not_grow_with_the_episode(monkeypatch):
    """Koko jakson 4× ylinäytteistys float64:nä oli masteroinnin huippu:
    5 min stereo 0,9 GB yksin, 47 min jakso ~21 GB — mikki ei mahtunut
    32 GB:n koneeseen (vst s13e03, 2026-10-06). Paloittain huippu on
    vakio plus tulos."""
    # Prosessorin polku: GPU:lla on oma vertailunsa (float32).
    monkeypatch.setenv("SPEECHMIX_NO_GPU", "1")
    import tracemalloc

    audio = np.random.default_rng(4).normal(0, 0.3, (2, RATE * 60))
    tracemalloc.start()
    chain._needed_gain(audio, chain.CEILING_DB)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    # Tulos on yksi kanava float64 = puolet syötteestä, palat ~0,25 lisää
    # (mitattu 0,75). Koko signaali kerralla oli yli nelinkertainen.
    assert peak < 1.0 * audio.nbytes, peak / audio.nbytes


def _envelope_reference(audio):
    """Huippuverho scipyn ``resample_poly``lla, kuten se laskettiin ennen."""
    from scipy import signal as _sig

    up = chain.LIMITER_OVERSAMPLE
    dense = np.abs(_sig.resample_poly(audio, up, 1, axis=-1)).max(axis=0)
    return dense.reshape(-1, up).max(axis=1)


@pytest.mark.parametrize("dtype", [np.float32, np.float64])
@pytest.mark.parametrize("shape", [(1, 1), (2, 5), (1, 21), (2, 1027),
                                   (2, chain._TRUE_PEAK_CHUNK + 11), (3, 96_001)])
def test_the_envelope_kernel_equals_resample_poly(monkeypatch, shape, dtype):
    """Ketjun ja masteroinnin katto lasketaan tästä verhosta, joten silmukan on
    annettava scipyn luvut. ARMilla scipykin sulauttaa kertolaskun ja
    yhteenlaskun, ja tulos on bitilleen sama; muualla viimeinen bitti saa elää.
    """
    import platform

    monkeypatch.setenv("SPEECHMIX_NO_GPU", "1")
    audio = np.random.default_rng(12).normal(0, 0.3, shape).astype(dtype)
    if shape[1] > 1000:
        audio[0, 400:460] = 0.0
        audio[-1, 700] = 1.0
    want = _envelope_reference(audio)
    pieces = [chain._envelope_piece(audio, start, shape[1])[2]
              for start in range(0, shape[1], chain._TRUE_PEAK_CHUNK)]
    got = np.concatenate(pieces)
    assert got.dtype == want.dtype == dtype
    if platform.machine().lower() in ("arm64", "aarch64"):
        np.testing.assert_array_equal(got, want)
    else:
        np.testing.assert_allclose(got, want, rtol=8 * np.finfo(dtype).eps, atol=0)


def test_the_envelope_does_not_go_through_resample_poly(monkeypatch):
    """Sama verho oli scipyllä puolet stemimiksauksen suoritinajasta."""
    from scipy import signal as _sig

    monkeypatch.setenv("SPEECHMIX_NO_GPU", "1")
    audio = np.random.default_rng(13).normal(0, 0.3, (2, 5000))
    want = _envelope_reference(audio)

    def slow(*args, **kwargs):
        raise AssertionError("resample_poly")

    monkeypatch.setattr(_sig, "resample_poly", slow)
    np.testing.assert_allclose(chain.peak_envelope(audio), want, rtol=1e-12)


def test_a_nan_in_the_audio_stays_visible_in_the_envelope(monkeypatch):
    """``np.max`` nosti NaN:n verhoon; silmukan vertailu ei saa piilottaa sitä."""
    monkeypatch.setenv("SPEECHMIX_NO_GPU", "1")
    audio = np.random.default_rng(14).normal(0, 0.3, (2, 3000))
    audio[0, 1500] = np.nan
    peak = chain.peak_envelope(audio)
    assert np.isnan(peak[1500])
    assert np.isfinite(peak[:1480]).all() and np.isfinite(peak[1520:]).all()


def _envelope_threads(monkeypatch):
    """Säikeet jotka laskevat verhon paloja."""
    import threading

    seen = set()
    real = chain._envelope_piece

    def recording(*args, **kwargs):
        seen.add(threading.get_ident())
        return real(*args, **kwargs)

    monkeypatch.setattr(chain, "_envelope_piece", recording)
    return seen


def test_the_envelope_uses_several_threads_when_it_may(monkeypatch):
    """Palat ovat toisistaan riippumattomia ja silmukka päästää GIL:n irti:
    mastering-vaiheessa muut ytimet ovat vapaina."""
    monkeypatch.setenv("SPEECHMIX_NO_GPU", "1")
    monkeypatch.setenv("SPEECHMIX_ENVELOPE_THREADS", "4")
    seen = _envelope_threads(monkeypatch)
    audio = np.random.default_rng(8).normal(0, 0.3, (2, chain._TRUE_PEAK_CHUNK * 24 + 99))
    chain.peak_envelope(audio)
    assert len(seen) > 1


def test_one_thread_runs_the_envelope_in_the_caller(monkeypatch):
    """``SPEECHMIX_ENVELOPE_THREADS=1``: kuten ennen, kutsujan säikeessä."""
    import threading

    monkeypatch.setenv("SPEECHMIX_NO_GPU", "1")
    monkeypatch.setenv("SPEECHMIX_ENVELOPE_THREADS", "1")
    seen = _envelope_threads(monkeypatch)
    audio = np.random.default_rng(8).normal(0, 0.3, (2, chain._TRUE_PEAK_CHUNK * 24 + 99))
    chain.peak_envelope(audio)
    assert seen == {threading.get_ident()}


@pytest.mark.parametrize("shape", [(2, 1), (2, 777), (1, chain._TRUE_PEAK_CHUNK * 7 + 5),
                                   (2, chain._TRUE_PEAK_CHUNK * 9)])
def test_threads_give_the_same_envelope_bit_for_bit(monkeypatch, shape):
    """Sama laskenta jokaiselle palalle, vain eri säikeessä: ei toleranssia."""
    monkeypatch.setenv("SPEECHMIX_NO_GPU", "1")
    audio = np.random.default_rng(9).normal(0, 0.3, shape)
    monkeypatch.setenv("SPEECHMIX_ENVELOPE_THREADS", "1")
    want = chain.peak_envelope(audio)
    monkeypatch.setenv("SPEECHMIX_ENVELOPE_THREADS", "4")
    got = chain.peak_envelope(audio)
    assert got.shape == want.shape and np.array_equal(got, want)
    peak_threaded = chain.true_peak(audio)
    monkeypatch.setenv("SPEECHMIX_ENVELOPE_THREADS", "1")
    assert peak_threaded == chain.true_peak(audio)


def test_a_failing_piece_raises_in_the_caller_and_a_closed_envelope_does_not_hang(monkeypatch):
    monkeypatch.setenv("SPEECHMIX_NO_GPU", "1")
    monkeypatch.setenv("SPEECHMIX_ENVELOPE_THREADS", "4")
    audio = np.random.default_rng(10).normal(0, 0.3, (2, chain._TRUE_PEAK_CHUNK * 12))
    pieces = chain._envelope_chunks_cpu(audio)
    next(pieces)
    pieces.close()  # ei jää odottamaan lopun paloja

    def broken(*args, **kwargs):
        raise RuntimeError("palan virhe")

    monkeypatch.setattr(chain, "_envelope_piece", broken)
    with pytest.raises(RuntimeError, match="palan virhe"):
        chain.peak_envelope(audio)


def test_peak_to_short_term_in_chunks_matches_and_stays_small(monkeypatch):
    """Sama 4× ylinäytteistys kokonaisena oli puheväylän seuraava
    muistihuippu (memray, 5 min synteettinen istunto, 2026-10-06)."""
    # Prosessorin polku: GPU:lla on oma vertailunsa (float32).
    monkeypatch.setenv("SPEECHMIX_NO_GPU", "1")
    import tracemalloc

    from scipy import signal as _sig

    rng = np.random.default_rng(5)
    mono = rng.normal(0, 0.1, RATE * 60)
    mono[RATE * 31 + 7] = 0.97
    whole = 20.0 * np.log10(np.abs(_sig.resample_poly(mono, 4, 1)).max() + 1e-12)
    assert abs(20.0 * np.log10(chain.true_peak(mono) + 1e-12) - whole) < 1e-9

    tracemalloc.start()
    chain.peak_to_short_term(mono, RATE)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert peak < 1.0 * mono.nbytes, peak / mono.nbytes


def _multiband_whole(audio, rate, threshold_db, ratio, max_gr_db, attack_ms, release_ms):
    """Vanha toteutus vertailuksi: kaistat ja kompressori koko signaalille."""
    parts = chain.split_bands(audio, rate, chain.BANDS_HZ)
    out = np.zeros_like(audio)
    for part in parts:
        level = chain._one_pole(np.abs(part).max(axis=0), rate, attack_ms)
        over = np.maximum(0.0, 20.0 * np.log10(level + 1e-9) - threshold_db)
        wanted = -np.minimum(over * (1.0 - 1.0 / max(ratio, 1.0001)), max_gr_db)
        instant = 10.0 ** (wanted / 20.0)
        gain = np.minimum(chain._one_pole(instant, rate, release_ms), instant)
        out = out + part * gain
    return out


def test_multiband_in_chunks_matches_the_whole_signal():
    audio = speech_like(seconds=7.3, level=0.3)
    audio = np.atleast_2d(audio)
    args = (RATE, -25.0, 3.0, chain.MAX_GR_DB, chain.PEAK_ATTACK_MS, chain.PEAK_RELEASE_MS)
    want = _multiband_whole(audio, *args)
    got = chain.multiband(audio, *args)
    assert got.shape == want.shape
    assert np.max(np.abs(got - want)) < 1e-9


def test_multiband_memory_does_not_grow_with_the_episode():
    """Monikaistakompressori piti kymmenkunta koko raidan kopiota float64:nä:
    5 minuutin raidalle 1,15 GB (memray, 2026-10-06), 47 minuutille ~11 GB.
    Paloittain kaistojen ja kompressorin suotimet jatkavat tilastaan, joten
    tulos on sama ja muisti vakio plus tulos."""
    import tracemalloc

    audio = np.atleast_2d(speech_like(seconds=60.0, level=0.3))
    tracemalloc.start()
    chain.multiband(audio, RATE, -25.0, 3.0)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    # Tulos on float64 (kuten ennenkin) = 2× float32-syöte, palat päälle:
    # mitattu 2,34. Kokonaisena sama mittaus oli 22,0.
    assert peak < 3.0 * audio.nbytes, peak / audio.nbytes


def _deess_whole(audio, rate):
    """Vanha toteutus vertailuksi."""
    from scipy import signal as _sig

    sos = _sig.butter(4, min(chain.DEESS_HZ, rate / 2 * 0.95) / (rate / 2), output="sos")
    low = _sig.sosfilt(sos, audio, axis=-1)
    high = audio - low
    level = chain._one_pole(np.abs(high).max(axis=0), rate, chain.DEESS_SMOOTH_MS)
    over = np.maximum(0.0, 20.0 * np.log10(level + 1e-9) - chain.DEESS_THRESHOLD_DB)
    reduction_db = -over * (1.0 - 1.0 / chain.DEESS_RATIO)
    gain = chain._one_pole(10.0 ** (reduction_db / 20.0), rate, chain.DEESS_SMOOTH_MS)
    return low + high * gain


def test_deess_in_chunks_matches_and_stays_small():
    """Sihinänpoisto piti kahdeksan koko raidan kopiota float64:nä:
    0,9 GB viiden minuutin raidalle (memray, 2026-10-06)."""
    import tracemalloc

    audio = np.atleast_2d(speech_like(seconds=7.3, level=0.3))
    assert np.max(np.abs(chain.deess(audio, RATE) - _deess_whole(audio, RATE))) < 1e-9

    long = np.atleast_2d(speech_like(seconds=60.0, level=0.3))
    tracemalloc.start()
    chain.deess(long, RATE)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert peak < 3.0 * long.nbytes, peak / long.nbytes


def test_limiter_curve_from_one_peak_envelope_equals_relimiting():
    """Rajoittimen vaatimus vakiovahvistukselle G saadaan yhdestä
    ylinäytteistetystä huippuverhosta: ylinäytteistys on lineaarinen.
    Sama tulos kuin ``limiter_gain(audio·G)``, mutta ilman uutta
    ylinäytteistystä jokaisella kierroksella."""
    audio = np.atleast_2d(speech_like(seconds=6.0, level=0.5))
    peak = chain.peak_envelope(audio)
    for gain_db in (-6.0, 0.0, 4.0, 9.5):
        lin = 10 ** (gain_db / 20)
        want = chain.limiter_gain(audio * lin, RATE)
        got = chain.limiter_curve(peak, gain_db, RATE)
        # 1e-6: testisignaali on float32, ja ``audio · G`` pyöristyy siinä
        # (~3e-7 eli 0,000003 dB); ``G · peak`` on float64.
        assert np.max(np.abs(got - want)) < 1e-6, gain_db


def test_dynamics_oversample_the_track_once(monkeypatch):
    """vst/pp 56 --verbose: rajoitin, budjetti, kaksi asettumiskierrosta ja
    PSR-vartija ylinäytteistivät 87 minuutin raidan kukin uudestaan —
    153 s 280:stä. Nyt kerran."""
    calls = {"n": 0, "measured": 0}
    real = chain.peak_envelope
    real_true_peak = chain.true_peak

    def counting(audio, *a, **k):
        calls["n"] += 1
        return real(audio, *a, **k)

    def measuring(audio, *a, **k):
        # PSR-vartijan tarkistus mittaa **rajoitetun** signaalin: oma asiansa.
        calls["measured"] += 1
        return real_true_peak(audio, *a, **k)

    monkeypatch.setattr(chain, "peak_envelope", counting)
    monkeypatch.setattr(chain, "true_peak", measuring)
    monkeypatch.setattr(chain, "_needed_gain", lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("_needed_gain called: oversampling again")))
    audio = np.atleast_2d(speech_like(seconds=30.0, level=0.3))
    out, _ = chain.process(audio, RATE, AudioSettings(), 0.0, True, -16.0, None)
    assert calls["n"] == 1          # true_peak (vartijan mittaus) on oma polkunsa
    assert out.shape == audio.shape


def test_peak_envelope_on_the_gpu_matches_the_cpu(monkeypatch):
    """Ylinäytteistys Metalilla (MLX): 10 min 2,07 → 0,20 s (2026-10-07).
    float32 GPU:lla, float64 CPU:lla: ero alle 0,0001 dB."""
    import sys

    if sys.platform != "darwin":
        assert chain._gpu_peak_envelope_available() is False
        return
    audio = np.random.default_rng(9).standard_normal((2, RATE * 30)) * 0.3
    assert chain._gpu_peak_envelope_available()
    gpu = chain.peak_envelope(audio)
    monkeypatch.setenv("SPEECHMIX_NO_GPU", "1")
    cpu = chain.peak_envelope(audio)
    assert gpu.shape == cpu.shape
    assert float(np.max(np.abs(20 * np.log10(gpu / cpu)))) < 1e-4


def test_compressors_and_deesser_run_as_fused_loops(monkeypatch):
    """Monikaista vei 87 minuutin raidalla 20 s, vaikka sen suotimet ovat
    1–3 s: aika meni numpyn kokonaisen taulukon kierroksiin (abs, log,
    exp, väliaikaiset). Seuraaja, vahvistuslaskin ja dB-muunnokset ovat
    nyt yksi käännetty silmukka (numba); erillistä ``_one_pole``-kierrosta
    ei tarvita."""
    def separate_round(*_args, **_kwargs):
        raise AssertionError("seuraaja omana kierroksenaan")

    monkeypatch.setattr(chain, "_one_pole", separate_round)
    audio = np.atleast_2d(speech_like(seconds=5.0, level=0.3))
    chain.multiband(audio, RATE, -25.0, 3.0)
    chain.compress(audio, RATE, -25.0, 3.0, chain.MAX_GR_DB, 5.0, 100.0)
    chain.deess(audio, RATE)


def test_declick_runs_its_two_filters_at_the_same_time(monkeypatch):
    """Ylä- ja alapäästö ovat toisistaan riippumattomat, ja scipy vapauttaa
    GIL:n niiden ajaksi. Mitattu 20 minuutista: peräkkäin 2,56 s, kahdessa
    säikeessä 1,34 s, tulos bitilleen sama. Este (barrier) aikakatkaisee jos
    toinen odottaa toisen loppumista."""
    import threading

    from scipy import signal as sp

    real = sp.sosfiltfilt
    meet = threading.Barrier(2, timeout=5)

    def together(sos, x, *args, **kwargs):
        meet.wait()
        return real(sos, x, *args, **kwargs)

    monkeypatch.setattr(sp, "sosfiltfilt", together)
    rng = np.random.default_rng(0)
    audio = rng.normal(0, 0.01, (1, 48000))
    chain.declick(audio, 48000, 0.5)


def test_multiband_compresses_its_bands_at_the_same_time(monkeypatch):
    """Kaistojen kompressorit ovat toisistaan riippumattomat ja käännetyt
    silmukat vapauttavat GIL:n. Mitattu 20 minuutista: jako 1,21 s ja
    kolmen kaistan kompressio 1,47 s peräkkäin."""
    import threading

    real = chain._compress_block
    meet = threading.Barrier(len(chain.BANDS_HZ) + 1, timeout=5)

    def together(*args):
        meet.wait()
        return real(*args)

    monkeypatch.setattr(chain, "_compress_block", together)
    rng = np.random.default_rng(0)
    chain.multiband(rng.normal(0, 0.1, (1, 48000)), 48000, -30.0, 3.0)


def test_deess_filters_the_next_piece_while_compressing(monkeypatch):
    """Sihinänpoiston silmukka palalle k ja alipäästö palalle k+1 samaan
    aikaan. Mitattu 20 minuutista: 1,2 s peräkkäin, ks. muutosloki."""
    import threading

    from scipy import signal as sp

    meet = threading.Barrier(2, timeout=5)
    real_filter = sp.sosfilt
    real_kernel = chain._kernels()["deess"]
    calls = {"filter": 0, "kernel": 0}

    def filt(*args, **kwargs):
        calls["filter"] += 1
        if calls["filter"] == 2:
            meet.wait()
        return real_filter(*args, **kwargs)

    def kernel(*args):
        calls["kernel"] += 1
        if calls["kernel"] == 1:
            meet.wait()
        return real_kernel(*args)

    monkeypatch.setattr(sp, "sosfilt", filt)
    monkeypatch.setitem(chain._KERNELS, "deess", kernel)
    rng = np.random.default_rng(0)
    chain.deess(rng.normal(0, 0.1, (1, 2 * chain._COMPRESS_CHUNK)), 48000)


def _chain_peak(audio):
    import tracemalloc

    chain.process(audio[:, : RATE * 5].copy(), RATE, AudioSettings(), 0.0, True,
                  -16.0, None)                   # käännökset ja välimuistit ensin
    tracemalloc.start()
    out, info = chain.process(audio.copy(), RATE, AudioSettings(), 0.0, True,
                              -16.0, None)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return peak / audio.nbytes, out, info


def test_the_limiter_section_does_not_hold_the_track_many_times():
    """Rajoitinosuus piti koko raidan float64-kopioita: rajoittamaton,
    huippuverho, käyrä, jokaisen kierroksen tulos ja edellinen, ja mittausten
    monot. Mitattu 5 min oikeaa puhetta (float32-syötteen kerrannaisina):
    PSR-vartijan rajoitin 17,0×, etupää (kompressorit) 6×. Rinnakkaiset
    stemit mahtuvat samaan muistiin vasta kun rajoitin ei ole huippu."""
    # Kolme minuuttia: GPU:n huippuverhon pala (2^21 näytettä) on vakio, ja
    # minuutin raidalla se näyttäisi raidan kerrannaiselta.
    audio = _spiky(seconds=180.0).astype(np.float32)
    ratio, _out, info = _chain_peak(audio)
    assert info.limiter_db < 0.0                   # rajoitin teki työtä
    assert ratio < 9.0, ratio


def test_the_plugin_runs_one_stem_at_a_time():
    """Rinnakkaiset stemit eivät aja liitännäistä yhtä aikaa: dxRevive
    jakaa jo yhden tiedoston koneen ytimille (``worker_count``), ja varanto
    on säiekohtainen."""
    import threading

    active, worst = [0], [0]
    lock = threading.Lock()

    class Plugin:
        def process(self, audio, rate, reset=True):
            with lock:
                active[0] += 1
                worst[0] = max(worst[0], active[0])
            time.sleep(0.2)
            with lock:
                active[0] -= 1
            return audio

    audio = np.atleast_2d(speech_like(seconds=4.0))
    runs = [threading.Thread(target=chain.process, args=(
        audio.copy(), RATE, AudioSettings(), 0.0, True, -16.0, Plugin()))
        for _ in range(2)]
    for run in runs:
        run.start()
    for run in runs:
        run.join()
    assert worst[0] == 1


def _declick_whole(audio, rate, sensitivity=0.5):
    """Koko raidan toteutus vertailuksi (ennen paloja, 2026-10-08)."""
    from scipy import signal as sp
    from scipy.ndimage import uniform_filter1d

    out = audio.copy()
    for channel in range(audio.shape[0]):
        data = audio[channel]
        high = np.abs(sp.sosfiltfilt(sp.butter(4, 4000, "hp", fs=rate, output="sos"), data))
        low = np.abs(sp.sosfiltfilt(sp.butter(4, 1000, "lp", fs=rate, output="sos"), data))
        window = max(1, int(0.05 * rate))
        local = uniform_filter1d(high, size=window)
        local_low = uniform_filter1d(low, size=window)
        plosive = low > local_low * 3.0
        factor = chain.DECLICK_FACTOR_MAX - (
            chain.DECLICK_FACTOR_MAX - chain.DECLICK_FACTOR_MIN
        ) * float(np.clip(sensitivity, 0.0, 1.0))
        allowed = chain.DECLICK_MAX_PER_SECOND * max(data.size / rate, 1e-9)
        gap = max(1, int(chain.DECLICK_MERGE_MS * rate / 1000.0))
        index = np.empty(0, dtype=np.intp)
        for _ in range(chain.DECLICK_ESCALATIONS):
            index = np.flatnonzero((high > local * factor) & ~plosive)
            if index.size == 0:
                break
            if 1 + int((np.diff(index) > gap).sum()) <= allowed:
                break
            factor *= 2.0
        else:
            continue
        if index.size == 0:
            continue
        for cluster in np.split(index, np.flatnonzero(np.diff(index) > gap) + 1):
            start = max(0, int(cluster[0]) - 10)
            end = min(data.size, int(cluster[-1]) + 10)
            if end - start >= int(0.01 * rate):
                continue
            before = np.arange(max(0, start - 20), start)
            after = np.arange(end, min(data.size, end + 20))
            if before.size <= 5 or after.size <= 5:
                continue
            reference = np.concatenate([before, after])
            out[channel, start:end] = np.interp(
                np.arange(start, end), reference, data[reference])
    return out


def _clicky(seconds=30.0, seed=5):
    """Puhetta, naksuja ja yksi naksu palan rajan päällä."""
    rng = np.random.default_rng(seed)
    audio = speech_like(seconds, level=0.2)
    for at in [*rng.uniform(0.5, seconds - 0.5, 12).tolist(), 5.0, 10.0 - 0.0005]:
        i = int(at * RATE)
        audio[0, i:i + 30] += np.hanning(30).astype(np.float32) * 0.5 * np.sin(
            2 * np.pi * 9000 * np.arange(30) / RATE).astype(np.float32)
    return audio


@pytest.mark.parametrize("sensitivity", [0.0, 0.5, 1.0])
def test_declick_in_pieces_matches_the_whole_track(monkeypatch, sensitivity):
    """Kokonaisena 69 minuutin mikki vei de-clickissä 15,6 GB (automixer,
    2026-10-08): kaistat ja niiden keskiarvot float64:nä koko raidalle,
    kaksi kerrallaan. Paloittain, reunoille marginaali joka kattaa
    suotimien vasteen. Kynnyksen nosto on koko raidan asia, joten palat
    keräävät vain ehdokkaat ja päätös tehdään niistä."""
    monkeypatch.setattr(chain, "_DECLICK_CHUNK", 5 * RATE)
    audio = _clicky()
    want = _declick_whole(audio, RATE, sensitivity)
    got = chain.declick(audio, RATE, sensitivity)
    assert np.any(want != audio)                # naksuja korjattiin
    assert np.flatnonzero(got != audio).tolist() == np.flatnonzero(want != audio).tolist()
    assert np.max(np.abs(got - want)) < 1e-9


def test_declick_memory_does_not_grow_with_the_track(monkeypatch):
    import tracemalloc

    # Pala on vakio (~0,2 GB minuutin palalla); pienempänä testi mittaa
    # sen mikä kasvaa raidan mukana.
    monkeypatch.setattr(chain, "_DECLICK_CHUNK", 5 * RATE)
    audio = _clicky(seconds=180.0)
    chain.declick(audio[:, : RATE * 5], RATE)
    tracemalloc.start()
    chain.declick(audio, RATE)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    # Tulos (1×) ja palat. Kokonaisena mitattu ks. yllä.
    assert peak < 2.0 * audio.nbytes, peak / audio.nbytes


def test_the_chain_can_take_the_track_over_and_keeps_the_envelope_compact():
    """Kaksi raidan kokoista kopiota lisää pois, tulos sama:
    kutsuja luovuttaa raidan (``[audio]``) eikä pidä sitä koko ketjun ajan,
    ja GPU:n huippuverho pysyy float32:na, jona GPU sen laskee. Mitattu
    3 min testisignaalilla: 8,0 × float32-syöte ennen."""
    import tracemalloc

    audio = _spiky(seconds=180.0).astype(np.float32)
    want, _ = chain.process(audio.copy(), RATE, AudioSettings(), 0.0, True, -16.0, None)
    nbytes = audio.nbytes
    handed = [audio]
    del audio
    tracemalloc.start()
    out, info = chain.process(handed, RATE, AudioSettings(), 0.0, True, -16.0, None)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert not handed                                # luovutettu
    assert np.array_equal(out, want)
    assert info.limiter_db < 0.0
    expected = 6.5 if chain._gpu_peak_envelope_available() else 7.5
    assert peak / nbytes < expected, peak / nbytes


def test_plugin_pieces_join_in_a_quiet_moment(monkeypatch):
    """dxRevive ajetaan paloina, ja palat eroavat hieman toisistaan
    (liitännäisen oma hidas sopeutuminen). v5 vs v5b (2026-10-08): suurin
    ero −5,7 dBFS juuri ensimmäisessä saumassa 8:00. Sauma siirretään
    lähimpään hiljaiseen kohtaan, jossa ero ei kuulu."""
    monkeypatch.setattr(chain, "PIECE_MIN", 10.0)
    seconds = 40.0
    n = int(seconds * RATE)
    rng = np.random.default_rng(3)
    audio = (0.2 * rng.standard_normal((1, n))).astype(np.float32)
    # Tauko 18,3–18,9 s, nimellisen sauman (20 s) haun sisällä.
    pause = slice(int(18.3 * RATE), int(18.9 * RATE))
    audio[:, pause] *= 0.001

    class Marked:
        def __init__(self, gain):
            self.gain = gain

        def process(self, x, rate, reset=True):
            return x * self.gain

    out = chain.apply_plugin([Marked(1.0), Marked(1.1)], audio, RATE)
    ratio = out[0] / np.where(audio[0] == 0, 1, audio[0])
    join = int(np.flatnonzero(np.abs(ratio - 1.1) < 1e-3)[0])
    assert pause.start <= join < pause.stop, join / RATE


INSTALLED = [
    {"name": "Accentize-dxRevive", "path": "/p/Accentize-dxRevive.vst3"},
    {"name": "FabFilter Pro-Q 3", "path": "/p/FabFilter Pro-Q 3.vst3"},
    {"name": "FabFilter Pro-L 2", "path": "/p/FabFilter Pro-L 2.vst3"},
]


def names(found):
    return [p["name"] for p in found]


def test_a_plugin_is_found_by_part_of_its_name():
    """Käyttäjä kirjoitti ``dxRevive``; tiedoston nimi on
    ``Accentize-dxRevive.vst3``. Kirjainkoolla, väliviivalla ja
    tiedostopäätteellä ei ole väliä."""
    for spec in ("dxRevive", "DXREVIVE", "dx revive", "dxRevive.vst3",
                 "Accentize-dxRevive"):
        assert names(chain.find_plugin(spec, INSTALLED)) == ["Accentize-dxRevive"]


def test_an_existing_path_is_taken_as_it_is(tmp_path):
    plug = tmp_path / "Oma.vst3"
    plug.mkdir()
    assert chain.find_plugin(str(plug), INSTALLED) == [
        {"name": "Oma", "path": str(plug)}
    ]


def test_an_ambiguous_name_returns_every_candidate():
    assert names(chain.find_plugin("fabfilter", INSTALLED)) == [
        "FabFilter Pro-Q 3", "FabFilter Pro-L 2"]


def test_a_misspelt_name_falls_back_to_the_closest():
    assert names(chain.find_plugin("dxrevise", INSTALLED)) == ["Accentize-dxRevive"]
    assert chain.find_plugin("ei-mitään-tällaista", INSTALLED) == []


def test_only_a_plugin_in_a_plugin_folder_counts_as_installed(tmp_path, monkeypatch):
    folder = tmp_path / "VST3"
    (folder / "Vendor" / "Deep.vst3").mkdir(parents=True)
    (folder / "Good.vst3").mkdir()
    (tmp_path / "Downloads" / "Evil.vst3").mkdir(parents=True)
    monkeypatch.setattr(chain, "PLUGIN_DIRS", (str(folder),))
    assert chain.is_installed(str(folder / "Good.vst3"))
    assert chain.is_installed(str(folder / "Vendor" / "Deep.vst3"))
    assert not chain.is_installed(str(tmp_path / "Downloads" / "Evil.vst3"))
    assert not chain.is_installed(f"{folder}/../Downloads/Evil.vst3")
    assert not chain.is_installed(str(folder))
    assert not chain.is_installed("")
