"""Päätöskerros: nopea kerros.

Saa valmiit verhokäyrät ruudukolle kohdistettuina ja päättää kynnyksistä,
vähimmäiskestoista ja päällekkäispuheen säännöstä leikkauslistan. Ajetaan
uudestaan joka kerta kun liukusäädintä liikautetaan, joten tässä ei saa olla
tiedostojen lukua eikä silmukoita yksittäisten näytteiden yli — vain numpyta ja
silmukka jaksojen (ei näytteiden) yli.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

# Maskiapurit ovat kirjastossa: sama logiikka ohjaa kuvan leikkausta ja
# äänen vaimennusta, eikä siitä saa olla kahta kopiota.
from speechmix.masks import (  # noqa: F401
    drop_short,
    open_windows,
    trim_end,
)
from speechmix.masks import (
    hops as _hops,
)
from speechmix.masks import (
    open_runs as _open_runs,
)
from speechmix.masks import (
    runs as _runs,
)

from . import cutrules, gallery
from .model import (
    HOP,
    LAYOUT_SINGLE,
    LONGTAKE_REACTION,
    LONGTAKE_REACTION_WIDE,
    LONGTAKE_STAY,
    OVERLAP_HOLD,
    OVERLAP_WIDE,
    Globals,
    Segment,
)

# Kuinka kaukaa katkaisukohtaa saa siirtää mitattuun reaktiohetkeen.
# Neljä sekuntia: tarpeeksi löytääkseen hetken, liian vähän siirtääkseen
# katkaisua paikkaan jossa puheenvuoro tuntuu jo eri kohdalta.
REACTION_REACH = 4.0

# Kuinka kaukaa leikkaus siirretään mitattuun liikehetkeen, sekunteina.
# Avainruutuja on noin yksi sekunnissa, joten lyhyempi ulottuva ei
# löytäisi liikettä ja pitempi siirtäisi leikkauksen liian kauas
# vuorenvaihdon tahdista.
MOTION_REACH = 1.5

WIDE = -2  # want-taulukon erikoisarvot
HOLD = -1

# Kuinka paljon kovinta hiljempi mikki on vielä omaa puhetta eikä vuotoa, dB.
# Mitattu pp 55:stä: kun molemmat mikit ylittivät kynnyksensä, toisen puhujan
# vuoto oli 17–23 dB kovinta alempana, aito päällekkäispuhe ±5 dB. Ilman
# tätä vuoto piti edellisen puhujan «äänessä» (häntä laskettiin siitä: 0:06
# ja 9:49 leikkasivat 0,7–0,8 s myöhässä) ja teki päällekkäispuhetta jota ei
# ollut — 708 kuvasta 142 hävisi kun vuoto jätettiin pois.
BLEED_DB = 12.0

# Puheenvuoro, ei äänipätkä. Verhokäyrä katkeilee tavutahdissa (mitattuna
# puhe mediaani 0,22 s, tauot 0,14 s), joten saman puhujan alle
# TURN_GAP-mittaiset tauot kuuluvat samaan vuoroon, ja vahvistus mitataan
# koko vuorosta. Alle TURN_MIN-mittainen vuoro on välihuudahdus: pp 55:n
# 13:08 oli 0,40 s «joo», joka riitti 0,4 s:n vahvistukseen ja vei kuvan.
# Kokeiltu 0,3/0,8, 0,3/1,0, 0,5/1,0 ja 0,3/1,2; 0,3/0,8 viipyi vähiten
# (mediaani 0,72 s, oli 1,06) ja poisti 13:08:n.
TURN_GAP = 0.3
TURN_MIN = 0.8

WIDE_LABEL = "Laaja"


# ------------------------------------------------------------------ syöte


@dataclass
class SpeakerLanes:
    """Yhden puhujan aineisto ruudukolla."""

    name: str
    level: np.ndarray  # dB, vahvistuskorjaus jo mukana
    on: np.ndarray  # bool, kynnyksen ylitys
    close_key: str | None  # lähikuvan media key, None jos ei lähikuvaa
    available: np.ndarray | None = None  # missä lähikuva on olemassa


@dataclass
class GroupShot:
    """Kuva joka näyttää useamman puhujan: kahden kuva, kolmen kuva.

    ``covers`` on puhujien indeksit ``Grid.speakers``issa. Laaja on sama asia
    kaikille puhujille, mutta se pidetään erikseen, koska ohjelma alkaa ja
    päättyy siihen ja pitkä puheenvuoro katkeaa siihen.
    """

    key: str
    label: str
    covers: tuple[int, ...]
    available: np.ndarray | None = None  # missä kuva on olemassa


@dataclass
class ShotLanes(GroupShot):
    """Yksi valittava kuva, riippumatta puhujien määrästä tai järjestyksestä."""

    context: bool = False


@dataclass
class Grid:
    """Päätöskerroksen syöte: kaikki ruudukolle kohdistettuna."""

    n: int  # ruudukon pituus (HOP-askelta)
    program_start: float  # aikajanan sekunneissa
    speakers: list[SpeakerLanes] = field(default_factory=list)
    wide_key: str = ""
    groups: list[GroupShot] = field(default_factory=list)
    # Lähde-XML:n omat leikkaukset, jotka ovat jatkuvuushyppyjä (ohjelman
    # sekunteja, ``program_start`` poistettuna): niiden kohdalla on leikkaus
    # ja eri kuva kummallakin puolella. Ks. ``_respect_edits``.
    edits: tuple[float, ...] = ()
    shots: list[ShotLanes] = field(default_factory=list)

    @property
    def context_key(self) -> str:
        """Ensisijainen ympäristökuva; yhden puhujan kuva ei ole oletuslaaja."""
        explicit = next((shot.key for shot in self.shots if shot.context), "")
        if explicit:
            return explicit
        if len(self.speakers) >= 2:
            roster = set(range(len(self.speakers)))
            return next((shot.key for shot in self.shots
                         if roster <= set(shot.covers)), "")
        return ""


    @property
    def duration(self) -> float:
        return self.n * HOP


@dataclass
class Decision:
    """Päätöksen tulos: leikkauslista ja esikatselun tarvitsemat taulukot."""

    segments: list[Segment]
    active: np.ndarray  # (puhujia, n) bool — esikatselupalkkia varten
    # (n,) int — kuvan indeksi Grid.shotsissa. Vanhassa, ilman shots-
    # valikoimaa rakennetussa ruudukossa puhujan/ryhmän indeksi tai WIDE.
    chosen: np.ndarray

    @property
    def rules(self) -> dict[str, int]:
        """Montako leikkausta kukin sääntö sijoitti, vahvin ensin.

        Syyt ovat kuvissa (``Segment.rule``); tämä on se muoto jota
        käyttöliittymä ja loki lukevat, jotta «miksi leikkaus on tässä» on
        yhdellä rivillä vastattavissa.
        """
        return cutrules.counts(self.segments)


# ------------------------------------------------------------------ päätös


def _groups_tightest_first(grid: Grid) -> list[int]:
    """Ryhmäkuvien indeksit, vähiten puhujia ensin.

    Tiukin kuva joka näyttää tarvittavat ihmiset on se johon leikataan:
    kahden kuva ennen kolmen kuvaa, kolmen kuva ennen laajaa.
    """
    return sorted(range(len(grid.groups)), key=lambda i: len(grid.groups[i].covers))


def _shot_active(grid: Grid, active: np.ndarray) -> np.ndarray:
    """Kuvakohtainen äänessäolo: puhujien rivit ja ryhmäkuvien rivit perään.

    Ryhmäkuva on äänessä kun joku sen puhujista on. Tällä rivillä häntä
    (L-cut) tietää milloin kuvassa olevat ovat vaienneet, samalla indeksillä
    kuin ``want``.
    """
    if grid.shots:
        return np.vstack([
            active[list(shot.covers)].any(axis=0) if shot.covers
            else np.zeros(grid.n, dtype=bool) for shot in grid.shots
        ])
    if not grid.groups:
        return active
    rows = [active[list(shot.covers)].any(axis=0) if shot.covers
            else np.zeros(grid.n, dtype=bool) for shot in grid.groups]
    return np.vstack([active, *rows]) if active.size else np.vstack(rows)


def voices(grid: Grid) -> tuple[np.ndarray, np.ndarray]:
    """Kuka puhuu milloinkin, ja mikkien tasot.

    Sama vastaus leikkaukselle ja esikatselulle: mikin ``on`` on myös toisen
    puhujan vuoto, joten pelkkä se näytti kaikkien puhuvan koko ajan.
    """
    count = len(grid.speakers)
    active = np.zeros((count, grid.n), dtype=bool)
    levels = np.full((count, grid.n), -200.0, dtype=np.float32)
    for i, sp in enumerate(grid.speakers):
        active[i] = sp.on
        if count >= 2:
            levels[i] = sp.level
    if count >= 2:
        # Vuoto ei ole puhetta, ks. BLEED_DB.
        loudest_on = np.where(active, levels, -300.0).max(axis=0)
        active &= levels >= loudest_on - BLEED_DB
    return active, levels


def _want_array(grid: Grid, g: Globals) -> tuple[np.ndarray, np.ndarray]:
    """Kunkin hetken toivottu kuva ilman kestorajoituksia.

    Arvot: puhujan indeksi on hänen lähikuvansa, ``len(speakers) + g``
    ryhmäkuva ``g``, WIDE laaja ja HOLD edellinen kuva.
    """
    n = grid.n
    count_speakers = len(grid.speakers)
    active, levels = voices(grid)

    want = np.full(n, HOLD, dtype=np.int32)
    if count_speakers == 0:
        return want, active
    if grid.shots:
        return _coverage_want(grid, g, active, levels), active

    count = active.sum(axis=0)
    # Vertailu vain äänessä olevien kesken. Hiljaisen mikin taso voi olla
    # korkein — kuuma mikki, iso vahvistus, eläväinen huone — eikä kuva
    # kuulu silti hänelle.
    masked = np.where(active, levels, -300.0)
    loudest = np.argmax(masked, axis=0)

    # Yksi äänessä: hänen lähikuvansa.
    single = count == 1
    want[single] = np.argmax(active, axis=0)[single]

    if count_speakers >= 2:
        many = count >= 2
        # Ohikiitävä myötäily ei ole päällekkäispuhetta.
        overlap = _open_runs(many, _hops(g.min_overlap))
        brief = many & ~overlap
        want[brief] = loudest[brief]

        if g.overlap_rule == OVERLAP_WIDE:
            # «Laaja» tarkoittaa kuvaa joka näyttää kaikki äänessä olevat.
            # Laaja näyttää aina, mutta kahden kuva näyttää kaksi
            # tiukemmin, joten se kysytään ensin.
            loose = overlap.copy()
            for index in _groups_tightest_first(grid):
                shot = grid.groups[index]
                outside = [i for i in range(count_speakers) if i not in shot.covers]
                shows_all = ~active[outside].any(axis=0) if outside else loose
                take = loose & shows_all
                if shot.available is not None:
                    take &= shot.available
                want[take] = count_speakers + index
                loose &= ~take
            want[loose] = WIDE if grid.wide_key else HOLD
        elif g.overlap_rule == OVERLAP_HOLD:
            want[overlap] = HOLD
        else:  # OVERLAP_LOUDER
            ordered = np.sort(masked, axis=0)
            margin = ordered[-1] - ordered[-2]
            strong = overlap & (margin >= g.dominance_db)
            want[strong] = loudest[strong]
            want[overlap & ~strong] = HOLD

    # Puhuja ilman lähikuvaa: tiukin ryhmäkuva jossa hän on, sitten laaja
    # (tai pidetään edellinen jos laajaa ei ole). Lähikuva joka puuttuu
    # tältä kohdalta: ryhmäkuva, sitten edellinen kuva.
    order = _groups_tightest_first(grid)
    for i, sp in enumerate(grid.speakers):
        mine = want == i
        if sp.close_key is None:
            fallback = WIDE if grid.wide_key else HOLD
        elif sp.available is not None:
            mine &= ~sp.available
            fallback = HOLD
        else:
            continue
        for index in order:
            shot = grid.groups[index]
            if i not in shot.covers:
                continue
            take = mine if shot.available is None else mine & shot.available
            want[take] = count_speakers + index
            mine &= ~take
        want[mine] = fallback

    return want, active


def _coverage_want(grid: Grid, g: Globals, active, levels) -> np.ndarray:
    """Tiukin saatavilla oleva kuva; tasatilanteessa pidetään nykyinen."""
    count = active.sum(axis=0)
    masked = np.where(active, levels, -300.0)
    loudest = np.argmax(masked, axis=0)
    overlap = _open_runs(count >= 2, _hops(g.min_overlap))
    required = active.copy()
    brief = (count >= 2) & ~overlap
    if g.overlap_rule != OVERLAP_WIDE:
        brief |= overlap
    required[:, brief] = False
    columns = np.flatnonzero(brief)
    required[loudest[columns], columns] = True
    eligible = count > 0
    if g.overlap_rule == OVERLAP_HOLD:
        eligible &= ~overlap
    elif g.overlap_rule != OVERLAP_WIDE and len(grid.speakers) >= 2:
        ordered = np.sort(masked, axis=0)
        eligible &= ~overlap | (ordered[-1] - ordered[-2] >= g.dominance_db)
    # Ehdokasmatriisi lasketaan vektoreina; ajallinen silmukka käy vain
    # kelvollisuusjaksojen rajat eikä yksittäisiä ruutuja.
    missing = 2 * len(grid.speakers) + 2
    scores = np.full((len(grid.shots), grid.n), missing, dtype=int)
    # Puhuja joka ei ole yhdessäkään kuvassa: kontekstikuva kelpaa hänelle,
    # muuten kuva jää toiseen puhujaan koko hänen puheenvuoronsa ajaksi.
    uncovered = {i for i in range(len(grid.speakers))
                 if not any(i in shot.covers for shot in grid.shots)}
    for index, shot in enumerate(grid.shots):
        outside = [i for i in range(len(grid.speakers))
                   if i not in shot.covers and not (shot.context and i in uncovered)]
        ok = eligible & (~required[outside].any(axis=0) if outside else True)
        if shot.available is not None:
            ok &= shot.available
        # Erityisesti merkattu kontekstikuva on tavallisen valinnan varakuva.
        # Peitosta päätelty laaja pysyy normaalina koko rosterin kuvana.
        context_cost = len(grid.speakers) + 1 if shot.context else 0
        scores[index, ok] = len(shot.covers) + context_cost
    best = scores.min(axis=0)
    candidates = scores == best
    candidates[:, best == missing] = False
    changes = np.flatnonzero(np.any(candidates[:, 1:] != candidates[:, :-1], axis=0)) + 1
    bounds = np.concatenate(([0], changes, [grid.n]))
    # Silmukka tavallisilla listoilla eikä numpy-kutsulla jaksoa kohden: 60 min
    # × 2 puhujaa on 17 000 jaksoa, ja ``flatnonzero`` jokaiselle oli 85 %
    # säätökierroksen laskennasta (158 ms -> 75 ms, M1 Max kuormitettuna).
    options = candidates[:, bounds[:-1]]
    tightest = np.where(options.any(axis=0), options.argmax(axis=0), HOLD).tolist()
    picks = []
    current = -1
    for allowed, first in zip(options.T.tolist(), tightest, strict=True):
        if first == HOLD:
            picks.append(HOLD)
            continue
        if current < 0 or not allowed[current]:
            current = first
        picks.append(current)
    want = np.repeat(np.array(picks, dtype=np.int32), np.diff(bounds))
    # Ympäristökuva säilyttää rytmikoneen laajan semantiikan: lyhytkin
    # vahvistettu päällekkäispuhe saa siihen leikata ilman vuorosuodatinta.
    context = next((i for i, shot in enumerate(grid.shots)
                    if shot.key == grid.context_key), None)
    if context is not None:
        want[want == context] = WIDE
    return want


def _turns(want: np.ndarray) -> np.ndarray:
    """Äänipätkät puheenvuoroiksi, ja välihuudahdukset pois.

    Saman kohteen välissä oleva alle ``TURN_GAP``in tauko (kukaan ei puhu)
    täytetään, ja alle ``TURN_MIN``in vuoro muutetaan pitämiseksi. Ks.
    vakioiden kommentti.
    """
    out = want.copy()
    gap = _hops(TURN_GAP)
    runs = list(_runs(out))
    for k in range(1, len(runs) - 1):
        start, end, target = runs[k]
        before, after = runs[k - 1][2], runs[k + 1][2]
        if target == HOLD and before == after and before >= 0 and end - start <= gap:
            out[start:end] = before
    need = _hops(TURN_MIN)
    for start, end, target in _runs(out):
        if target >= 0 and end - start < need:
            out[start:end] = HOLD
    return out


def _compute_tempo(active: np.ndarray, n: int) -> np.ndarray:
    """Keskustelun paikallinen tempo (1/f-vaihtelu liukuvalla ikkunalla).

    Reunoilla ikkuna liukuu sisäänpäin eikä kutistu: se on aina yhtä monta
    askelta, jolloin ohjelman alku ja loppu vertautuvat samaan mittaan kuin
    keskikohta. Nollilla täytetty konvoluutio näytti alun ja lopun aina
    hitaimpana mahdollisena aineistona — tempo osui alarajaan riippumatta
    siitä mitä siinä puhuttiin, ja vähimmäiskesto venyi viidenneksen
    ensimmäisten ja viimeisten 22 sekunnin ajaksi. Ohjelmaa lyhyempi ikkuna
    kattaa koko ohjelman.

    Summataulukko eikä konvoluutio: ikkuna on 2250 askelta, ja suora
    konvoluutio maksoi kahden tunnin ohjelmasta 75 ms — suurimman osan koko
    päätöskerroksesta, joka on se kerros jonka on pysyttävä millisekunneissa.
    """
    if active.size == 0 or n == 0:
        return np.ones(n, dtype=np.float32)
    changes = np.sum(
        np.abs(np.diff(active.astype(np.int8), axis=1, prepend=0)), axis=0
    ).astype(np.float64)
    window = min(_hops(45.0), n)  # 45 sekunnin liukuva ikkuna
    total = np.concatenate(([0.0], np.cumsum(changes)))
    index = np.arange(n)
    lo = np.clip(index - window // 2, 0, n)
    hi = np.clip(lo + window, 0, n)
    lo = np.maximum(hi - window, 0)
    rate = (total[hi] - total[lo]) / np.maximum(hi - lo, 1)
    mean_rate = float(np.mean(rate))
    if mean_rate <= 0.0:
        # Kukaan ei puhu: tempo on yksi, ei nollalla jakoa. Epsilon summan
        # päällä olisi harhainen — harvassa vuorottelussa keskinopeus on
        # tuhannesosia, ja tuhannesosaan lisätty epsilon siirtää temposta
        # prosentteja.
        return np.ones(n, dtype=np.float32)
    return np.clip(rate / mean_rate, 0.7, 1.4).astype(np.float32)


def _last_speech(active: np.ndarray) -> np.ndarray:
    """Kullekin hetkelle viimeisin indeksi, jolloin puhuja oli äänessä (-1 = ei koskaan).

    Kumulatiivinen maksimi kerran, jotta hännän lattian saa jokaisessa
    leikkauskohdassa vakioajassa. Silmukka jaksojen yli olisi tässä turha:
    tämä on kaksi numpy-ajoa koko taulukon yli.
    """
    if active.size == 0:
        return active.astype(np.int32)
    index = np.arange(active.shape[1], dtype=np.int32)
    return np.maximum.accumulate(np.where(active, index, -1), axis=1)


def _cut_points(
    want: np.ndarray,
    g: Globals,
    tempo: np.ndarray | None = None,
    active: np.ndarray | None = None,
    initial_target: int = WIDE,
) -> list[tuple[float, int]]:
    """Kestorajoitukset: vahvistusaika, ennakko (J-cut), häntä (L-cut), tempo.

    Palauttaa ``(aika, kuvaindeksi, sääntö)``. Sääntö on se termi joka
    sijoitti leikkauksen: puheenvuoron alku (``dialogue`` tai ``voice``)
    vai vähimmäiskeston lattia (``min-shot``). Ks. ``cutrules.py``.

    Ennakko ja häntä ovat saman leikkauskohdan kaksi reunaa. Ennakko vetää
    leikkausta aikaisemmaksi, seuraavan puhujan ääntä edelle; häntä on lattia,
    joka pitää edellisen puhujan kuvassa vielä hänen puheensa jälkeen. Kumpi
    voittaa, ratkeaa tauon pituudesta: pitkän tauon jälkeen leikataan
    ennakolla, nopeassa vuoronvaihdossa jäädään edelliseen kasvoihin sen
    aikaa mitä häntä sanoo — se on L-cut.

    Häntä koskee vain puhujan kuvasta lähtemistä. Laajassa ei ole kasvoja
    joihin viivähtää, joten sieltä leikataan aina ennakolla.

    Häntää pidempi vastaus ehtii kuvaan, lyhyempi ei: jos lattia siirtää
    leikkauksen jakson yli, kuva jää edelliseen puhujaan.
    """
    confirm = _hops(g.confirm)
    current = initial_target
    cuts: list[tuple[float, int, str]] = [(0.0, initial_target, cutrules.PROGRAMME)]
    last_cut = -g.min_shot
    hang = g.hang if (g.hang > 0 and active is not None and active.size) else 0.0
    last_speech = _last_speech(active) if hang else None

    for start, end, target in _runs(want):
        if target in (HOLD, current):
            continue
        if (end - start) < confirm:
            continue

        # 1/f tempo skaalaa paikallista vähimmäiskestoa luonnollisen vaihtelun saavuttamiseksi
        if tempo is not None and start < tempo.size:
            local_min = max(0.4, g.min_shot / float(np.sqrt(tempo[start])))
        else:
            local_min = g.min_shot

        voice = start * HOP - g.lead
        floor = last_cut + local_min
        at = max(voice, floor, 0.0)
        # Kumpi termi voitti, on leikkauksen syy: puheenvuoron alku on
        # aineistoa, vähimmäiskeston lattia on kelloa. Syy kulkee kuvan
        # mukana vientiin asti, jotta tahdinapaisu tietää mitä se saa
        # siirtää ja miksi leikkaus on tässä.
        if voice >= floor and voice >= 0.0:
            rule = cutrules.DIALOGUE if g.lead > 0 else cutrules.VOICE
        else:
            rule = cutrules.MIN_SHOT
        if hang and current >= 0 and not active[current, start]:
            # Kuvassa oleva puhuja on jo vaiennut: hänen kasvonsa jäävät
            # hännän verran, vaikka seuraava olisi jo äänessä. Jos hän on yhä
            # äänessä — päällekkäispuhe — hännälle ei ole paikkaa: leikkaus ei
            # johdu siitä että hän lopetti.
            spoke = int(last_speech[current, start])
            if spoke >= 0:
                tail = (spoke + 1) * HOP + hang
                if tail > at:
                    at, rule = tail, cutrules.DIALOGUE
        if at >= end * HOP:
            continue  # ennakko, häntä ja minimikesto söivät koko jakson
        cuts.append((at, target, rule))
        current = target
        last_cut = at
    return cuts


def _find_breath_point(
    grid: Grid | None, speaker_angle: str, target_time: float, window: float = 1.5
) -> float:
    """Etsii luontevan tauko- tai hengähdyskohdan leikkaukselle."""
    if grid is None:
        return target_time
    shown = _lanes_of(grid, speaker_angle)
    if not shown or shown[0].on.size == 0:
        return target_time

    t_rel = target_time - grid.program_start
    t_start = max(0.0, t_rel - window)
    t_end = min(grid.duration, t_rel + window)
    i0 = int(round(t_start / HOP))
    i1 = int(round(t_end / HOP))
    if i1 <= i0:
        return target_time

    # Ryhmäkuvassa tauko on hetki jolloin kukaan kuvassa olevista ei puhu,
    # ja taso on kovimman heistä.
    sub_on = np.any([lane.on[i0:i1] for lane in shown], axis=0)
    # 1. Ensisijaisesti etsitään taukoa (on == False)
    if not np.all(sub_on):
        runs = _runs(sub_on.astype(np.int8))
        pause_runs = [(r_start, r_end) for r_start, r_end, val in runs if not val]
        if pause_runs:
            best = max(pause_runs, key=lambda p: p[1] - p[0])
            mid_idx = i0 + (best[0] + best[1]) // 2
            return grid.program_start + mid_idx * HOP

    # 2. Jos puhe on tasaista eikä äänessä ole selkeää notkahdusta (>3 dB), pysytään tavoiteajassa
    sub_level = np.max([lane.level[i0:i1] for lane in shown], axis=0)
    if sub_level.size > 0:
        min_val = float(np.min(sub_level))
        max_val = float(np.max(sub_level))
        if max_val - min_val >= 3.0:
            min_idx = i0 + int(np.argmin(sub_level))
            return grid.program_start + min_idx * HOP

    return target_time


def _lanes_of(grid: Grid, angle: str) -> list[SpeakerLanes]:
    """Kuvassa näkyvien puhujien rivit: lähikuvan puhuja tai ryhmäkuvan puhujat."""
    for shot in grid.shots:
        if shot.key == angle:
            return [grid.speakers[i] for i in shot.covers]
    for sp in grid.speakers:
        if sp.close_key and sp.close_key == angle:
            return [sp]
    for shot in grid.groups:
        if shot.key == angle:
            return [grid.speakers[i] for i in shot.covers]
    return []


def _available_between(sp: SpeakerLanes, grid: Grid, start: float, end: float) -> bool:
    """Onko puhujan lähikuva olemassa koko välillä [start, end)."""
    if sp.available is None:
        return True
    lo = int(round((start - grid.program_start) / HOP))
    hi = int(round((end - grid.program_start) / HOP))
    lo, hi = max(0, lo), min(grid.n, hi)
    if hi <= lo:
        return False
    return bool(sp.available[lo:hi].all())


def _reaction_point(
    grid: Grid | None, marks, avoid_angle: str, target: float, window: float
):
    """Lähin **mitattu** reaktiohetki tavoiteajan ympäriltä.

    Aikakatkaisu tietää vain että aikaa on kulunut; mittaus tietää että
    jotain tapahtuu. Jälkimmäinen on vahvempi signaali, joten kun pitkä
    puheenvuoro on katkaistava ja lähellä on mitattu hetki, katkaisu
    siirretään siihen. Ilman sitä katkaisukohta on kellon valitsema ja
    kuunteljan kasvot sattumaa.

    Palauttaa ``(aika, kulma, nimi)`` tai ``None``. Haku on kaksi
    ``flatnonzero``ta muutaman sadan ruudun yli, eli päätöskerroksen
    millisekuntibudjetissa.
    """
    if marks is None or grid is None or not grid.speakers:
        return None
    centre = int(round((target - grid.program_start) / HOP))
    low = max(0, centre - int(round(window / HOP)))
    high = min(grid.n, centre + int(round(window / HOP)))
    if high <= low:
        return None
    best = None
    for index, speaker in enumerate(grid.speakers):
        if not speaker.close_key or speaker.close_key == avoid_angle:
            continue
        if index >= marks.shape[0]:
            continue
        hits = np.flatnonzero(marks[index, low:high])
        if not hits.size:
            continue
        pick = int(hits[np.argmin(np.abs(hits - (centre - low)))])
        at = grid.program_start + (low + pick) * HOP
        distance = abs(at - target)
        if best is None or distance < best[0]:
            best = (distance, at, speaker.close_key, speaker.name)
    return best[1:] if best else None


def _movement_snap(segments: list[Segment], g: Globals, motion, grid: Grid):
    """Siirtää leikkaukset lähimpään mitattuun liikehetkeen.

    Leikkaus liikkeen päälle kätkeytyy: katsojan silmä seuraa liikettä
    eikä leikkauskohtaa. ``motion`` on ``(kulmien avaimet, (kulmia, n)
    totuustaulukko)`` kuten reaktiohetkien marks. Liikettä etsitään siitä
    kulmasta joka on ruudulla ennen leikkausta — saapuvan kuvan liike ei
    kätke mitään, koska se ei ole vielä näkynyt. Siirto tehdään vain jos
    kumpikin puoli jää vähintään ``min_shot`` pituiseksi.
    """
    if motion is None:
        return segments
    keys, marks = motion
    if marks is None or not keys:
        return segments
    # Napsautus ei saa venyttää kuvaa aineistoon jota ei ole: kulman
    # saatavuus rajaa siirron kuten se rajaa alkuperäisen valinnankin.
    if grid.shots:
        available = {shot.key: shot.available for shot in grid.shots}
    else:
        available = {lane.close_key: lane.available
                     for lane in grid.speakers if lane.close_key}
        available.update({shot.key: shot.available for shot in grid.groups})
    row_of = {key: index for index, key in enumerate(keys)}
    reach = int(round(MOTION_REACH / HOP))
    out = list(segments)
    for i in range(1, len(out)):
        prev, cur = out[i - 1], out[i]
        row = row_of.get(prev.angle)
        if row is None or row >= marks.shape[0]:
            continue
        boundary = float(cur.start)
        centre = int(round((boundary - grid.program_start) / HOP))
        low = max(0, centre - reach)
        high = min(grid.n, centre + reach + 1)
        if high <= low:
            continue
        hits = np.flatnonzero(marks[row, low:high])
        if not hits.size:
            continue
        pick = int(hits[np.argmin(np.abs(hits - (centre - low)))])
        at = grid.program_start + (low + pick) * HOP
        if at == boundary:
            continue
        if at - prev.start < g.min_shot or cur.end - at < g.min_shot:
            continue
        # Vain venyvä puoli vaatii tarkistuksen: jos leikkaus aikaistuu,
        # saapuva kuva alkaa aiemmin, ja jos se myöhäistyy, lähtevä kuva
        # jatkuu pidempään. Venyvän kulman on oltava olemassa koko
        # lisävälillä, muuten ruudulle nousisi kuvaa jota ei ole.
        if at < boundary:
            grew, span = cur.angle, (at, boundary)
        else:
            grew, span = prev.angle, (boundary, at)
        mask = available.get(grew)
        if mask is not None:
            lo = int(round((span[0] - grid.program_start) / HOP))
            hi = int(round((span[1] - grid.program_start) / HOP))
            lo, hi = max(0, lo), min(grid.n, hi)
            if hi > lo and not mask[lo:hi].all():
                continue
        out[i - 1] = replace(prev, end=at)
        out[i] = replace(cur, start=at, rule=cutrules.CUT_ON_ACTION)
    return out


def _force_wide(
    segments: list[Segment],
    g: Globals,
    wide_label: str,
    wide_key: str,
    grid: Grid | None = None,
    marks=None,
) -> list[Segment]:
    """Katkaisee pitkän puheenvuoron laajaan tai reaktiokuvaan.

    Yksi lähikuva ei kanna loputtomiin: kun sama puhuja pitää lattiaa
    ``wide_every`` sekuntia, kuva vaihtuu laajaan tai reaktioon.
    """
    if g.wide_every <= 0 or not wide_key:
        return segments
    stay = g.long_take_rule == LONGTAKE_STAY
    # Kumpikin reaktiosääntö käyttää mitattuja hetkiä; ero on siinä mitä
    # katkaisun sisään mahtuu.
    reaction = g.long_take_rule in (LONGTAKE_REACTION, LONGTAKE_REACTION_WIDE)
    through_wide = g.long_take_rule == LONGTAKE_REACTION_WIDE
    hold = max(g.wide_hold, g.min_shot)
    reaction_wide_hold = max(g.wide_hold + g.min_shot, 2 * g.min_shot)

    def alt_target(speaker_angle: str, start: float, end: float) -> tuple[str, str]:
        """Mihin katkaisu menee: reaktiokuvaan jos sellainen on, muuten laajaan.

        Kulman on oltava olemassa koko sen ajan jonka se on kuvassa.
        Monikamerassa kulma voi puuttua osasta kokonaan, ja siihen
        leikkaaminen tuottaisi viennissä kuvan jota ei ole.
        """
        if reaction and grid is not None:
            for other in grid.speakers:
                if not other.close_key or other.close_key == speaker_angle:
                    continue
                if _available_between(other, grid, start, end):
                    return other.close_key, other.name
        return wide_key, wide_label

    out: list[Segment] = []
    for seg in segments:
        if seg.angle == wide_key or seg.duration <= g.wide_every:
            out.append(seg)
            continue
        if stay:
            target_cut = seg.start + g.wide_every
            cut = _find_breath_point(
                grid, seg.angle, target_cut, window=min(1.5, g.wide_every * 0.2)
            )
            measured = _reaction_point(
                grid, marks if reaction else None, seg.angle, target_cut,
                window=min(REACTION_REACH, g.wide_every * 0.35))
            stop_rule = cutrules.LONG_TAKE
            if measured is not None:
                cut = measured[0]
                stop_rule = cutrules.REACTION
            if cut < seg.start + g.min_shot or seg.end - cut < g.min_shot:
                cut = target_cut
                stop_rule = cutrules.LONG_TAKE
            if seg.end - cut < g.min_shot:
                # Loppu on liian lyhyt omaksi kuvakseen; puhuja jatkaa.
                out.append(seg)
                continue
            insert_key, insert_label = alt_target(seg.angle, cut, seg.end)
            out.append(Segment(seg.angle, seg.label, seg.start, cut))
            out.append(Segment(insert_key, insert_label, cut, seg.end,
                               rule=stop_rule))
            continue
        cursor = seg.start
        to_alt = False
        while cursor < seg.end:
            step_len = hold if to_alt else g.wide_every
            if to_alt and through_wide and grid is not None:
                candidate_end = min(cursor + reaction_wide_hold, seg.end)
                candidate, _ = alt_target(seg.angle, cursor, candidate_end)
                if candidate != wide_key:
                    step_len = reaction_wide_hold
            target_stop = min(cursor + step_len, seg.end)
            stop_rule = cutrules.LONG_TAKE
            if not to_alt and target_stop < seg.end and grid is not None:
                stop = _find_breath_point(
                    grid, seg.angle, target_stop, window=min(1.5, g.wide_every * 0.2)
                )
                # Mitattu hetki voittaa hengähdyskohdan: hengähdys kertoo
                # että tähän *voi* leikata, mitattu hetki että tässä on
                # jotain katsottavaa.
                measured = _reaction_point(
                    grid, marks if reaction else None, seg.angle, target_stop,
                    window=min(REACTION_REACH, g.wide_every * 0.35))
                if measured is not None:
                    stop = measured[0]
                    stop_rule = cutrules.REACTION
                if stop < cursor + g.min_shot or seg.end - stop < g.min_shot:
                    stop = target_stop
                    stop_rule = cutrules.LONG_TAKE
            else:
                stop = target_stop

            if seg.end - stop < g.min_shot:
                stop = seg.end
            if to_alt and seg.end - cursor < step_len + g.min_shot:
                # Katko jatkuisi vuoronvaihtoon asti eikä puhujaan palattaisi:
                # vaihto katkaisee oton joka tapauksessa. Muuten kuva näyttää
                # kuulijan, laajan ja saman kuulijan puhumassa.
                out[-1] = replace(out[-1], end=seg.end)
                break
            if to_alt:
                insert_key, insert_label = alt_target(seg.angle, cursor, stop)
                # Reaktio, laaja, takaisin: kolme kuvaa yhden sijaan, kun
                # katkaisun kesto riittää kumpaankin omaksi kuvakseen.
                # Alle sen se olisi kaksi välähdystä eikä kahta kuvaa.
                pivot = stop - max(g.min_shot, g.wide_hold)
                if (through_wide and insert_key != wide_key and wide_key
                        and stop - pivot >= g.min_shot
                        and pivot - cursor >= g.min_shot):
                    out.append(Segment(insert_key, insert_label, cursor, pivot,
                                       rule=stop_rule))
                    out.append(Segment(wide_key, wide_label, pivot, stop,
                                       rule=stop_rule))
                else:
                    out.append(Segment(insert_key, insert_label, cursor, stop,
                                       rule=stop_rule))
            else:
                piece = replace(seg, start=cursor, end=stop)
                if cursor > seg.start + 1e-9:
                    piece = replace(piece, rule=stop_rule)
                out.append(piece)
            cursor = stop
            to_alt = not to_alt
    return _merge(out)


def _bookend_wide(
    segments: list[Segment], g: Globals, wide_label: str, wide_key: str
) -> list[Segment]:
    """Ohjelma alkaa ja päättyy laajaan. Aina, eikä se ole säädin.

    Se on leikkauskonventio eikä makuasia. Ensimmäinen kuva kertoo missä
    ollaan ja keitä on paikalla; lähikuvasta alkava ohjelma pudottaa
    katsojan keskelle kasvoja tietämättä huonetta. Viimeinen päästää irti,
    ja lähikuvaan päättyvä jää roikkumaan.

    Miksi ei valintana: sen poistaminen on Final Cutissa yksi veto, ja
    juuri se tekee siitä huonon säätimen. Oletuksen kääntäminen maksaa
    yhden vedon kerran; valinta maksaa jokaiselle käyttäjälle yhden
    päätöksen, ja päätöksiä on jo se määrä jonka takia ensimmäisellä
    ruudulla on järjestys eikä luettelo. Sama peruste kuin panoroinnin
    määrällä, joka ei ole liuku.

    Kesto on ohjelman oma ``min_shot`` eikä oma vakionsa: pään ja hännän
    kuvat ovat kuvia siinä missä muutkin. Oma luku ajautuisi
    rytmiprofiilien kanssa eri suuntaan, sillä hektinen 1,4 s ja
    rauhallinen 4,5 s tarkoittavat eri kuvaa. Sama valinta kuin
    reaktiokuvien marginaalilla, joka on ``min_shot`` eikä oma vakionsa.

    Jos kuvasta ei saa irrotettua laajaa jättämättä loppuosaa alle
    minimin, koko kuva on laaja: yksi kunnollinen kuva on parempi kuin
    kaksi välähdystä. Lyhyellä ohjelmalla se tarkoittaa pelkkää laajaa, ja
    se on rehellinen vastaus ohjelmalle johon ei mahdu kolmea kuvaa.
    """
    if not segments or not wide_key:
        return segments

    out = list(segments)

    first = out[0]
    if first.angle == wide_key and first.duration < g.min_shot and len(out) > 1:
        # Ohjelma alkoi jo laajalla, mutta ennakko leikkasi puheen alkuun:
        # pp 55:n laaja kesti 0,52 s. Laaja venytetään ohjelman omaan
        # minimiin, ja minimiä lyhyemmäksi jäävä seuraava kuva on laajaa.
        head = first.start + g.min_shot
        while len(out) > 1 and out[1].end - head < g.min_shot:
            out[0] = replace(first, end=out[1].end, rule=cutrules.PROGRAMME)
            del out[1]
        if len(out) > 1 and out[1].start < head:
            out[0] = replace(first, end=head, rule=cutrules.PROGRAMME)
            out[1] = replace(out[1], start=head, rule=cutrules.PROGRAMME)
    elif first.angle != wide_key:
        if first.duration >= 2 * g.min_shot:
            head = first.start + g.min_shot
            out[0] = replace(first, start=head)
            out.insert(0, Segment(wide_key, wide_label, first.start, head,
                                  rule=cutrules.PROGRAMME))
        else:
            out[0] = replace(first, angle=wide_key, label=wide_label,
                             rule=cutrules.PROGRAMME)

    last = out[-1]
    if last.angle != wide_key:
        if last.duration >= 2 * g.min_shot:
            tail = last.end - g.min_shot
            out[-1] = replace(last, end=tail)
            out.append(Segment(wide_key, wide_label, tail, last.end,
                               rule=cutrules.PROGRAMME))
        else:
            out[-1] = replace(last, angle=wide_key, label=wide_label,
                              rule=cutrules.PROGRAMME)

    return out


def _without_wide(segments: list[Segment], wide_key: str) -> list[Segment]:
    """Laajan paikalla pysyy edellinen lähikuva (alussa seuraava).

    Pystyssä laaja on rajaus eikä laaja kuva, ja käyttäjä halusi mieluummin
    aina lähikuvan (2026-10-12). Laajan tuottavat päällekkäispuhe, pitkän
    puheenvuoron katkaisu ja päätykuvat; kaikki korvautuvat samalla tavalla
    kuin «Pidä nykyinen». Jos lähikuvia ei ole lainkaan, mitään ei vaihdeta.
    """
    if not wide_key or all(s.angle == wide_key for s in segments):
        return segments
    out = list(segments)
    for index, seg in enumerate(out):
        if seg.angle != wide_key:
            continue
        donor = next((o for o in reversed(out[:index]) if o.angle != wide_key),
                     None) or next(o for o in out[index:] if o.angle != wide_key)
        out[index] = Segment(donor.angle, donor.label, seg.start, seg.end)
    return out


def _merge(segments: list[Segment]) -> list[Segment]:
    """Yhdistää peräkkäiset saman kuvan jaksot ja pudottaa tyhjät."""
    merged: list[Segment] = []
    for seg in segments:
        if seg.end <= seg.start:
            continue
        if merged and merged[-1].angle == seg.angle:
            merged[-1].end = seg.end
        else:
            merged.append(seg)
    return merged


def _split_at(segments: list[Segment], t: float) -> list[Segment]:
    """Jakaa kuvan kohdasta ``t`` kahtia, jos kohta on sen sisällä."""
    eps = 1e-6
    out: list[Segment] = []
    for seg in segments:
        if seg.start + eps < t < seg.end - eps:
            out.append(replace(seg, end=t))
            out.append(replace(seg, start=t))
        else:
            out.append(seg)
    return out


def _speaker_at(grid: Grid, active: np.ndarray, at: float) -> tuple[str, str] | None:
    """Lähikuva sille joka puhuu hetkellä ``at`` (muuten lähin edeltävä, muuten ensimmäinen)."""
    i = min(max(int(at / HOP), 0), max(grid.n - 1, 0))
    candidates = [k for k, sp in enumerate(grid.speakers) if sp.close_key]
    if not candidates:
        return None
    for j in range(i, -1, -1):
        talking = [k for k in candidates if active[k, j]]
        if talking:
            best = max(talking, key=lambda k: float(grid.speakers[k].level[min(j, grid.n - 1)]))
            sp = grid.speakers[best]
            return sp.close_key, sp.name
        if i - j > int(10.0 / HOP):  # ei kaukaa: sitä ei enää kuule
            break
    sp = grid.speakers[candidates[0]]
    return sp.close_key, sp.name


def _respect_edits(
    segments: list[Segment], grid: Grid, g: Globals, active: np.ndarray
) -> list[Segment]:
    """Lähde-XML:n jatkuvuushypyt: leikkaus ja eri kuva kummallakin puolella.

    Käyttäjä on leikannut lähdettä (poistanut kohdan) ja se näkyy kuvassa,
    jos sama kamera jatkuu hypyn yli. Hyppykohtaan tulee siksi aina leikkaus,
    ja jos kuva olisi sama molemmin puolin, hypyn jälkeinen kuva vaihdetaan
    ``min_shot``in ajaksi: lähikuvan jälkeen laajaksi, laajan jälkeen sille
    joka puhuu. Sen jälkeen jatketaan alkuperäisellä kuvalla. Jos jäännös
    jäisi alle minimin, koko hypyn jälkeinen kuva on vaihtokuva.
    """
    if not grid.edits:
        return segments
    out = list(segments)
    for edit in sorted(grid.edits):
        t = grid.program_start + edit
        out = _split_at(out, t)
        i = next((k for k, s in enumerate(out) if abs(s.start - t) < 1e-6), None)
        if i is None or i == 0:
            continue
        # Saumasta jäänyt pala alle ``min_shot`` on välähdys (pp 57: 0,08 s
        # ennen hyppyä): se liitetään viereiseen kuvaan, ja vasta sen jälkeen
        # katsotaan onko hypyn kohdalla sama kuva molemmin puolin.
        if out[i - 1].duration < g.min_shot - 1e-6 and i >= 2:
            out[i - 2] = replace(out[i - 2], end=out[i - 1].end)
            del out[i - 1]
            i -= 1
        if out[i].duration < g.min_shot - 1e-6 and i + 1 < len(out):
            out[i + 1] = replace(out[i + 1], start=out[i].start)
            del out[i]
            if i >= len(out):
                continue
            # leikkaus pysyy hypyn kohdassa: uusi kuva alkaa siitä
        left, right = out[i - 1], out[i]
        if left.angle != right.angle:
            continue
        if right.angle == grid.wide_key:
            alt = _speaker_at(grid, active, edit)
        else:
            alt = (grid.wide_key, WIDE_LABEL) if grid.wide_key else None
        if not alt or not alt[0] or alt[0] == right.angle:
            continue
        hold = min(g.min_shot, right.duration)
        if right.duration - hold < g.min_shot:
            hold = right.duration
        pieces = [replace(right, angle=alt[0], label=alt[1], end=right.start + hold,
                          focus="", punch=False, rule=cutrules.SOURCE_EDIT)]
        if right.duration - hold > 1e-6:
            pieces.append(replace(right, start=right.start + hold,
                                  rule=cutrules.SOURCE_EDIT))
        out[i : i + 1] = pieces
    return out


#: Valinnan viereen jäävä tätä lyhyempi automaattinen pala liitetään
#: valintaan: asetusten muutos siirtää leikkauksia, ja jäännös olisi välähdys
#: (sama vikaluokka kuin pp 57:n 0,08 s saumassa).
SLIVER_SECONDS = 0.5


def apply_angles(segments: list[Segment], angles, labels: dict[str, str]) -> list[Segment]:
    """Käyttäjän kulmavalinnat automaattisen leikkauksen päälle.

    ``angles`` on ``(alku, loppu, raita)`` aikajanan sekunteina ilman
    päällekkäisyyksiä. Valinta voittaa kaikki säännöt, myös lyhimmän keston.
    Tuntematon raita ohitetaan.
    """
    out = list(segments)
    for start, end, key in angles:
        if key not in labels:
            continue
        out = _split_at(_split_at(out, start), end)
        out = [replace(s, angle=key, label=labels[key], manual=True,
                       rule=cutrules.MANUAL)
               if s.start >= start - 1e-6 and s.end <= end + 1e-6 else s for s in out]
    joined: list[Segment] = []
    for seg in out:
        if joined:
            last = joined[-1]
            if last.manual and not seg.manual and seg.end - seg.start < SLIVER_SECONDS:
                joined[-1] = replace(last, end=seg.end)
                continue
            if seg.manual and not last.manual and last.end - last.start < SLIVER_SECONDS:
                joined[-1] = replace(seg, start=last.start)
                continue
            if (seg.manual or last.manual) and seg.angle == last.angle:
                joined[-1] = replace(last, end=seg.end, manual=True)
                continue
        joined.append(seg)
    return joined


def _angle_labels(grid: Grid) -> dict[str, str]:
    """Valittavissa olevat raidat ja niiden nimilaput, kuten päätöksessä."""
    labels = {sp.close_key: sp.name for sp in grid.speakers if sp.close_key}
    labels.update((shot.key, shot.label) for shot in grid.groups)
    labels.update((shot.key, shot.label) for shot in grid.shots)
    if grid.wide_key or grid.context_key:
        labels[grid.context_key if grid.shots else grid.wide_key] = WIDE_LABEL
    return labels


def decide(grid: Grid, g: Globals, marks=None, motion=None, angles=(), beat=None) -> Decision:
    """Leikkauslista. Tämän on pyörittävä millisekunneissa.

    ``marks`` on valinnainen ``(puhujia, n)`` totuustaulukko mitatuista
    reaktiohetkistä. ``motion`` on valinnainen ``(kulmien avaimet,
    (kulmia, n) totuustaulukko)`` mitatuista liikehetkistä, joihin
    leikkaukset siirretään lyhyen ulottuvan sisällä. ``beat`` on valinnainen
    ``cutrules.BeatGrid``: musiikkipohjan tahtiruudukko, jolle kellon
    sijoittamat leikkaukset siirretään puolen iskun ikkunan sisällä.
    Taulukkoja eikä rajapintoja: päätöskerros ei lue tiedostoja, ks.
    CLAUDE.md.
    """
    if grid.shots:
        grid = replace(grid, wide_key=grid.context_key)
    want, active = _want_array(grid, g)
    tempo = _compute_tempo(active, grid.n)
    # Pysty ilman asettelua: laaja on rajaus, ei laaja kuva (pp 56: ensimmäinen
    # kuva oli laaja rajattuna pystyyn, kolmannes huoneesta). Alku- ja
    # loppulaajaa ei silloin ole; asettelussa laaja näkyy kokonaisena ja
    # sääntö pätee.
    bookends = not (g.vertical and g.vertical_layout == LAYOUT_SINGLE)
    if grid.wide_key and bookends:
        initial_target = WIDE
    else:
        initial_target = next(
            (int(t) for _, _, t in _runs(want) if t >= 0),
            0 if grid.speakers else WIDE,
        )
    cuts = _cut_points(
        _turns(want), g, tempo=tempo, active=_shot_active(grid, active),
        initial_target=initial_target,
    )
    total = grid.duration

    segments: list[Segment] = []
    for index, (at, target, rule) in enumerate(cuts):
        end = cuts[index + 1][0] if index + 1 < len(cuts) else total
        if end <= at:
            continue
        if grid.shots and target >= 0:
            shot = grid.shots[target]
            key, label = shot.key, shot.label
        elif target == WIDE:
            key, label = grid.wide_key, WIDE_LABEL
        elif target >= len(grid.speakers):
            shot = grid.groups[target - len(grid.speakers)]
            key, label = shot.key, shot.label
        else:
            sp = grid.speakers[target]
            key, label = (sp.close_key or grid.wide_key), sp.name
            if not sp.close_key:
                label = WIDE_LABEL
        if not key and grid.speakers:
            first_sp = next((s for s in grid.speakers if s.close_key), None)
            if first_sp:
                key, label = first_sp.close_key, first_sp.name
        segments.append(
            Segment(key, label, grid.program_start + at, grid.program_start + end,
                    rule=rule)
        )
    segments = _merge(segments)
    segments = _movement_snap(segments, g, motion, grid)
    segments = _force_wide(segments, g, WIDE_LABEL, grid.wide_key,
                           grid=grid, marks=marks)
    if bookends:
        segments = _merge(_bookend_wide(segments, g, WIDE_LABEL, grid.wide_key))
    else:
        segments = _merge(_without_wide(segments, grid.wide_key))
    # Viimeisenä eikä ``_merge``n jälkeen: yhdistäminen purkaisi leikkauksen.
    segments = _respect_edits(segments, grid, g, active)
    # Tahdinapaisu on vinouma eikä sijoittaja (``cutrules``): se siirtää vain
    # kellon sijoittamat leikkaukset, ja siksi se ajetaan kaikkien
    # sijoittajien jälkeen mutta ennen käyttäjän omia valintoja.
    if beat is not None:
        segments = cutrules.snap(segments, beat, g.min_shot)
    segments = apply_angles(segments, angles, _angle_labels(grid))

    # Esikatselua varten: mikä kuva milläkin hetkellä.
    chosen = np.full(grid.n, WIDE, dtype=np.int32)
    key_to_index = {
        sp.close_key: i for i, sp in enumerate(grid.speakers) if sp.close_key
    }
    key_to_index.update(
        (shot.key, len(grid.speakers) + i) for i, shot in enumerate(grid.groups)
    )
    if grid.shots:
        key_to_index = {shot.key: i for i, shot in enumerate(grid.shots)}
    for seg in segments:
        lo = int(round((seg.start - grid.program_start) / HOP))
        hi = int(round((seg.end - grid.program_start) / HOP))
        chosen[max(0, lo) : max(0, hi)] = key_to_index.get(seg.angle, WIDE)

    # Galleria ja parit oikeiksi kameroiksi vasta esikatselun taulukon jälkeen:
    # selite näyttää gallerian omana kuvanaan, vienti näkee lähikuvat.
    segments = gallery.resolve(segments, grid)
    return Decision(segments=segments, active=active, chosen=chosen)
