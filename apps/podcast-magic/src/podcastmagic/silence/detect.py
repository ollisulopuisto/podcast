"""Puhejaksojen paikannus aikajanalta.

Sanan aikaleima on **tiedoston** aikaa. Alue kertoo mistä kohtaa tiedostoa se
alkaa (``Offset``) ja mihin kohtaan aikajanaa se on sijoitettu (``Start``),
joten sanan paikka aikajanalla on ``Start + (s - Offset)``. Sama tiedosto voi
esiintyä aikajanalla useaan kertaan eri kohdissa; siksi muunnos tehdään
alueittain eikä tiedostoittain.
"""

from __future__ import annotations

import os
from bisect import bisect_left
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from itertools import pairwise
from math import isnan

import numpy as np

from nhsx.read import RegionInfo, Word
from silencelearn import RegionLookup
from speechmix import grid
from speechmix.dsp import FLOOR_DB

from .. import audio as audio_io
from ..nhsx import Session, TrackInfo, locate


@dataclass
class TrackResult:
    """Yhden raidan puhejaksot aikajanalla."""

    name: str
    intervals: list[tuple[float, float]] = field(default_factory=list)
    words_seen: int = 0
    words_quiet: int = 0
    # Sanat jotka kuuluivat, mutta kuuluivat kovempaa toisella raidalla.
    # Eri asia kuin ``words_quiet``: vuoto ei ole hiljaista, se on
    # hiljaisempaa kuin sama puhe omalla mikillä.
    words_bled: int = 0
    # Monelta sanalta taso tosiasiassa mitattiin. Eri asia kuin «tarkistus
    # on päällä»: ilman ääntä levyllä tarkistus on päällä eikä mittaa mitään.
    words_levelled: int = 0
    # Sanat jotka olivat käsin vaimennetun alueen sisällä (``learn``): käyttäjän
    # oma päätös on tosi, eikä Whisperin kuulema sana avaa sitä.
    words_hand_muted: int = 0
    missing_audio: list[str] = field(default_factory=list)


class AudioCache:
    """Puretut raidat muistissa ajon ajan.

    Tason tarkistus lukee samaa tiedostoa tuhansien sanojen kohdalta. Purku
    kerran on sekunteja, purku sanaa kohti olisi tunteja.

    Kattona on tavumäärä eikä tiedostojen määrä. Ennen raitoja oli muistissa
    kaksi, ja ajo käy raidat läpi kahdesti (vuotovertailu ja sanat): kolmen
    raidan kierto kahden paikan läpi ei osu kertaakaan, ja jokainen tiedosto
    purettiin joka kierroksella uudestaan. Mitattu kolmella 60 minuutin
    raidalla: 6 purkua, ja opitulla kynnyksellä 8, nyt 3. Tunnin raita on
    int16:na 115 MB, joten kattoon mahtuu viisi 75 minuutin raitaa (720 MB).
    """

    LIMIT_BYTES = 1_000_000_000
    #: Montako tiedostoa puretaan yhtä aikaa (oma ffmpeg kullekin).
    DECODERS = min(4, os.cpu_count() or 1)

    def __init__(self) -> None:
        self._data: "OrderedDict[str, np.ndarray | None]" = OrderedDict()
        self._limit: int | None = self.LIMIT_BYTES

    @contextmanager
    def unbounded(self):
        """Pitää kaikki tiedostot muistissa blokin ajan, ja palaa sen jälkeen kattoon.

        Kynnyksen opettaminen vertaa jokaisen ikkunan kohdalla myös muita
        raitoja. Jos raidat eivät mahtuisi kaikki, jokainen haku purkaisi
        tunnin äänen uudestaan.
        """
        self._limit = None
        try:
            yield self
        finally:
            self._limit = self.LIMIT_BYTES
            self._evict()

    @property
    def _bytes(self) -> int:
        return sum(samples.nbytes for samples in self._data.values() if samples is not None)

    def _evict(self) -> None:
        """Pudottaa vanhimmat kunnes katto riittää; viimeksi haettu jää aina."""
        while self._limit is not None and len(self._data) > 1 and self._bytes > self._limit:
            self._data.popitem(last=False)

    @staticmethod
    def _decode(path: str) -> np.ndarray | None:
        try:
            return audio_io.decode_pcm(path)
        # Puuttuva tai rikki ääni ei kaada ajoa: muut raidat käsitellään silti.
        except Exception:
            return None

    def load(self, paths) -> None:
        """Purkaa tiedostot etukäteen, muutama kerrallaan.

        Lopettaa kun puolet katosta on täynnä: loput puretaan haettaessa.
        """
        todo = [p for p in dict.fromkeys(paths) if p not in self._data]
        with ThreadPoolExecutor(max_workers=self.DECODERS) as pool:
            for i in range(0, len(todo), self.DECODERS):
                if self._limit is not None and self._bytes > self._limit / 2:
                    break
                batch = todo[i:i + self.DECODERS]
                for path, samples in zip(batch, pool.map(self._decode, batch), strict=True):
                    self._data[path] = samples
        self._evict()

    def get(self, path: str) -> np.ndarray | None:
        if path in self._data:
            self._data.move_to_end(path)
            return self._data[path]
        samples = self._data[path] = self._decode(path)
        self._evict()
        return samples


class SessionFiles:
    """Istunnon tiedostojen sanat ja polut, kumpikin haettuna kerran.

    Raita on usein leikattu satoihin alueisiin jotka viittaavat samaan
    tiedostoon. Sanat luettiin XML:stä joka alueelle uudestaan (150 aluetta ×
    3 raitaa: 456 lukua, 23 s profiloidusta 89 s:sta), ja polku haettiin
    levyltä joka sanalle, puuttuvalle tiedostolle koko kansiopuusta.

    Tehdään yhtä laskentaa varten eikä säilytetä: litterointi kirjoittaa sanat
    samaan puuhun.
    """

    def __init__(self, session: Session, extra_dir: str = ""):
        self.session = session
        self.extra_dir = extra_dir
        self._words: dict[str, tuple[list[Word], list[float] | None]] = {}
        self._paths: dict[str, str] = {}

    def words(self, region: RegionInfo) -> list[Word]:
        """Alueen tiedoston sanat; järjestetyistä vain alueeseen osuvat."""
        if region.ref not in self._words:
            info = self.session.file_by_id(region.ref)
            words = info.words() if info is not None else []
            starts = [w.start for w in words]
            ordered = not any(isnan(s) for s in starts) and all(
                a <= b for a, b in pairwise(starts))
            self._words[region.ref] = words, starts if ordered else None
        words, starts = self._words[region.ref]
        begin, end = region.offset, region.offset + region.length
        if starts is None or isnan(begin) or isnan(end):
            return words
        return words[bisect_left(starts, begin):bisect_left(starts, end)]

    def path(self, ref: str) -> str:
        """Polku levyllä, tai tyhjä kun tiedostoa ei ole."""
        if ref not in self._paths:
            info = self.session.file_by_id(ref)
            self._paths[ref] = locate(self.session, info, self.extra_dir) if info else ""
        return self._paths[ref]


def is_muted(region) -> bool:
    """Onko alue vaimennettu: ``Muted="True"`` (käsin tai aiemmasta ajosta)."""
    elem = getattr(region, "elem", None)
    value = elem.get("Muted") if elem is not None else None
    return str(value or "").strip().lower() in ("1", "true")


def region_words(files: SessionFiles, region: RegionInfo):
    """Alueeseen osuvat sanat aikajanalle muunnettuina.

    Sanan loppu leikataan alueen loppuun. Alueen ulkopuolelle jäävä osa ei ole
    olemassa aikajanalla, eikä sen perusteella pidä pidentää kuuluvaa jaksoa.
    """
    file_info = files.session.file_by_id(region.ref)
    if file_info is None:
        return
    for word in files.words(region):
        if word.start < region.offset or word.start >= region.offset + region.length:
            continue
        start = region.start + (word.start - region.offset)
        end = min(region.end, start + word.length)
        if end <= start:
            continue
        yield word, file_info, start, end


def probe_windows(files: SessionFiles) -> list[tuple[float, float, str]]:
    """Kaikkien raitojen sanat ohjelma-aikajanalla, yhtenä listana.

    Järjestys on sama kuin ``speech_intervals``in kulku — raita, alue, sana —
    jotta raidan oma osuus tästä listasta vastaa alkio alkiolta sitä
    järjestystä jossa sen sanat käsitellään.
    """
    out: list[tuple[float, float, str]] = []
    for track in files.session.tracks:
        for region in track.regions:
            for _word, _info, start, end in region_words(files, region):
                out.append((start, end, track.name))
    return out


def noise_floor_of(samples: np.ndarray) -> float:
    """Raidan oma pohjakohina desibeleinä.

    Sääntö on kirjastosta — ``grid.smooth`` tasoittaa tavukohtaisen värinän ja
    ``grid.noise_floor`` lukee 20. persentiilin — mutta tasot mitataan tällä
    puolella. Syy on muisti: ``grid.speech_grid`` ottaa kaikki raidat yhtä
    aikaa liukulukuina, ja tämän sovelluksen istunto on viisi raitaa kertaa
    75 minuuttia, eli int16:na 575 MB ja liukulukuina yli kaksi kertaa se.
    Katto on kaksi tiedostoa, ja käyrä on raidasta megatavun luokkaa.

    Sama ``audio.dbfs`` mittaa tässä ja sanan kohdalla: pohjan ja sanan pitää
    olla samalla asteikolla, tai marginaali niiden välillä ei tarkoita mitään.

    Digitaalinen hiljaisuus on ``-inf`` ja se on mittaustulos, ei puuttuva
    mittaus — mutta persentiili ``-inf``:istä on ``-inf``, ja silloin mikä
    tahansa marginaali sen yli päästäisi kaiken läpi. Siksi lattia on
    kirjaston ``FLOOR_DB``.
    """
    total = audio_io.duration(samples)
    if total <= grid.FRAME_SEC:
        return FLOOR_DB

    frame = int(grid.FRAME_SEC * audio_io.SAMPLE_RATE)
    n = len(samples)
    if n <= frame:
        return FLOOR_DB

    # Float64 kertaalleen; int16 skaalataan [-1, 1] kuten dbfs() tekee.
    # float32 menetti tarkkuutta kumulatiivisessa neliösummassa (pienet
    # erot isosta kokonaissummasta pyöristyivät nollaksi).
    cumsum = np.empty(n + 1, dtype=np.float64)
    cumsum[0] = 0.0
    x = cumsum[1:]
    x[:] = samples
    if samples.dtype == np.int16:
        x /= 32768.0

    # Kumulatiivinen neliösumma: jokaisen hypyn keskinelio on O(1)-haku,
    # joten dbfs-kutsua ei tarvitse toistaa Python-silmukassa joka hypylle.
    # 75-minuuttisella tiedostolla tämä on ~225 000 dbfs-kutsua vähemmän
    # ja mitattuna noin 770 ms -> ~440 ms (n. 1.7x). Kaikki samassa
    # taulukossa: tunnin raidalle toinen olisi 460 MB lisää.
    np.square(x, out=x)
    np.cumsum(x, out=x)

    start_times = np.arange(0.0, total - grid.FRAME_SEC, grid.HOP_SEC)
    starts = (start_times * audio_io.SAMPLE_RATE).astype(np.int64)
    ends = np.minimum(starts + frame, n)

    mean_sq = (cumsum[ends] - cumsum[starts]) / float(frame)
    mean_sq = np.maximum(mean_sq, 0.0)

    rms = np.sqrt(mean_sq)
    with np.errstate(divide="ignore", invalid="ignore"):
        db = 20.0 * np.log10(np.maximum(rms, 1e-12))

    curve = np.maximum(db, FLOOR_DB).astype(np.float32)
    return float(grid.noise_floor(grid.smooth(curve, hop_sec=grid.HOP_SEC)))


def dominant_words(
    session: Session,
    settings,
    cache: AudioCache | None = None,
    extra_dir: str = "",
    margins: dict | None = None,
    voices: dict | None = None,
) -> dict:
    """Raita -> onko sen jokainen sana omaa puhetta vai vuotoa.

    ``margins`` (raita -> desibeliä) korvaa ``settings.dominance``in raidoille
    joille käyttäjän vaimennuksista on opittu oma ero-raja
    (``calibrate.Calibration.dominance``). Muilla raidoilla käytetään
    oletusta.

    ``voices`` (raita -> ``silencelearn.Voice``) korvaa koko desibelisäännön
    raidoilla joille on opittu malli: se tietää kuinka paljon kukin toinen
    mikki vuotaa juuri tähän.

    **Tämä on kopio, ei tuonti.** Sama päätös samalla vakiolla on jo
    ``speechmix.grid.speech_grid``issa (``DOMINANCE_DB = 6.0``,
    ``levels >= loudest - dominance_db``), ja tämä sovellus ei käytä
    ``speechmix``iä lainkaan — ei tuontia, ei riippuvuutta. Kopio tehtiin
    sanan tarkkuuden vuoksi: vaimennus tarvitsee tiedon siitä mikä alue jää
    auki, ei liu'utettavaa vahvistuskäyrää. Se ei tee siitä vähemmän kopiota,
    ja ``speech_grid`` osaa lisäksi sen mitä tämä ei: aktiivisuus mitataan
    raidan omasta pohjakohinasta eikä absoluuttisesta kynnyksestä.

    Kun ääniketju tuodaan, tämä korvataan sillä. Ks. CLAUDE.md, «Tämä sovellus
    ei käytä speechmixiä lainkaan» — siinä on taulukko siitä mikä korvaa minkä.

    Jokaisen raidan taso mitataan **jokaisen** sanan kohdalta, myös toisten
    raitojen sanojen, koska vertailu on se mikä ratkaisee. Ohjelma-aika
    käännetään kunkin raidan omaksi tiedostoajaksi sen omalla alueella —
    sama kaava kuin muualla, ``offset + (t - start)``.

    Raidat mitataan yksi kerrallaan, joten ``AudioCache``n katto riittää
    pitkällekin jaksolle: jos kaikki eivät mahdu muistiin, vanhin puretaan
    myöhemmin uudestaan. Yksi mittaus on muutama tuhat näytettä.

    Tyhjä tulos tarkoittaa «sääntöä ei sovelleta»: yksi raita, ei sanoja,
    tai ``dominance`` nollassa. Yhdellä mikillä ei ole mihin verrata.
    """
    margins, voices = margins or {}, voices or {}
    if (settings.dominance <= 0 and not margins and not voices) or len(session.tracks) < 2:
        return {}
    files = SessionFiles(session, extra_dir)
    windows = probe_windows(files)
    if not windows:
        return {}

    cache = cache or AudioCache()
    levels = np.full((len(session.tracks), len(windows)), -np.inf)
    # Mitattiinko taso lainkaan. Eri asia kuin taso itse: digitaalinen
    # hiljaisuus on -inf ja on mittaustulos, puuttuva tiedosto on -inf eikä
    # ole. Yhteen laskettuna raita jonka tiedosto ei aukea häviäisi joka
    # vertailun ja vaikenisi kokonaan.
    measured = np.zeros(levels.shape, dtype=bool)
    wanted = []
    for row, track in enumerate(session.tracks):
        lookup = RegionLookup(sorted(track.regions, key=lambda r: r.start))
        for column, (start, end, _name) in enumerate(windows):
            region = lookup.at(start)
            path = files.path(region.ref) if region is not None else ""
            if path:
                file_start = region.offset + (start - region.start)
                wanted.append((row, column, path, file_start, file_start + (end - start)))
    cache.load(path for _row, _column, path, _begin, _end in wanted)
    for row, column, path, begin, end in wanted:
        samples = cache.get(path)
        if samples is None:
            continue
        levels[row, column] = audio_io.dbfs(samples, begin, end)
        measured[row, column] = True

    # Vain mitatut kilpailevat kovimman paikasta, ja mittaamatta jäänyt sana
    # jää: tiedon puute ei ole päätös vaientaa. Sama sääntö kuin
    # ``speech_intervals``issa puuttuvalle tiedostolle — liikaa vaimennettu
    # jakso on pahempi virhe kuin liian vähän vaimennettu, koska
    # jälkimmäisen kuulee kerran ja edellisestä puuttuu puhetta.
    loudest = np.where(measured, levels, -np.inf).max(axis=0)
    # Raitakohtainen kaista; ``inf`` on «sääntö pois» raidalle jolle ei ole
    # omaa rajaa eikä oletusta.
    margin = np.array([
        margins.get(t.name, settings.dominance if settings.dominance > 0 else np.inf)
        for t in session.tracks])[:, None]
    keep = ~measured | (levels >= loudest - margin)

    out = {}
    for row, track in enumerate(session.tracks):
        mine = [i for i, (_s, _e, name) in enumerate(windows) if name == track.name]
        voice = voices.get(track.name)
        if voice is not None:
            for i in mine:
                if measured[row, i]:
                    keep[row, i] = voice.owns(float(levels[row, i]), {
                        other.name: float(levels[k, i]) if measured[k, i] else None
                        for k, other in enumerate(session.tracks) if k != row
                    })
        out[track.name] = keep[row, mine]
    return out


def speech_intervals(
    session: Session,
    track: TrackInfo,
    settings,
    cache: AudioCache | None = None,
    extra_dir: str = "",
    dominance=None,
    calibration=None,
    edited: float = 0.0,
) -> TrackResult:
    """Yhden raidan puhejaksot aikajanalla.

    ``dominance`` on ``dominant_words``in tälle raidalle antama lista: tosi
    siellä missä sana on omaa puhetta. Ilman sitä käyttäydytään kuten ennen.

    ``calibration`` (``calibrate.Calibration``) on tämän raidan käsin
    vaimennetuista alueista opittu kynnys: kun siinä on kynnys, sana jonka taso
    jää sen alle on hiljainen, pohja + herkkyys -sääntö jää käyttämättä.
    Ilman kynnystä (ei opittu) raita ajetaan tavallisella säännöllä. Kun
    siinä on malli (``voice``), ``dominance`` on jo mallin päätös, tasoa ei
    verrata mihinkään, ja muokatun ajan (``edited``) vaimentamattomat sanat
    jäävät: käyttäjä on kuullut ne, ja hänen merkintänsä voittaa mallin. Kun
    ``settings.learn`` on päällä, käsin vaimennetun alueen sanat eivät avaa
    sitä: ne lasketaan mutta eivät koskaan päädy kuuluviin jaksoihin.
    """
    result = TrackResult(name=track.name)
    cache = cache or AudioCache()
    files = SessionFiles(session, extra_dir)
    missing: set[str] = set()
    floors: dict[str, float] = {}
    learned_voice = calibration is not None and calibration.voice is not None

    for region in track.regions:
        hand_muted = settings.learn and is_muted(region)
        for word, file_info, start, end in region_words(files, region):
            index = result.words_seen
            result.words_seen += 1

            # Käyttäjän oma vaimennus ennen kaikkea muuta: se on tieto, ei
            # arvaus, ja kynnys on opittu juuri tällaisista alueista.
            if hand_muted:
                result.words_hand_muted += 1
                continue

            if learned_voice and start < edited:
                result.intervals.append((start, end))
                continue

            # Vuototarkistus ennen kynnystä: se on tarkempi vastaus samaan
            # kysymykseen, ja lukema kertoo kumpi sanan pudotti.
            if dominance is not None and index < len(dominance) and not dominance[index]:
                result.words_bled += 1
                continue

            if settings.rms:
                path = files.path(region.ref)
                if not path:
                    missing.add(file_info.name)
                    # Ilman ääntä tasoa ei voi mitata. Sana päästetään läpi:
                    # liikaa vaimennettu haastattelu on pahempi virhe kuin
                    # liian vähän vaimennettu.
                else:
                    samples = cache.get(path)
                    if samples is None:
                        missing.add(file_info.name)
                    else:
                        result.words_levelled += 1
                        # Pohja kerran per tiedosto: se ei riipu sanasta, ja
                        # koko raidan käyrän laskeminen tuhannesti olisi
                        # tunteja siinä missä kerran on sekunti.
                        if path not in floors:
                            floors[path] = noise_floor_of(samples)
                        level = audio_io.dbfs(samples, word.start, word.end)
                        if learned_voice:
                            limit = -np.inf
                        elif calibration is not None and calibration.threshold is not None:
                            limit = calibration.threshold
                        else:
                            limit = floors[path] + settings.sensitivity
                        if level < limit:
                            result.words_quiet += 1
                            continue

            result.intervals.append((start, end))

    result.intervals.sort()
    result.missing_audio = sorted(missing)
    return result
