"""Galleria ja parit: laajan korvike kun laajaa ei ole.

Etänä tallennetussa jaksossa jokaisella on oma tiedostonsa: yksi kasvo ja
yksi ääni. Laajaa ei ole, joten rytmikoneen laajan paikat (alku, loppu,
pitkän puheenvuoron katko, päällekkäispuhe) jäävät ilman kuvaa. Käyttäjän
valinta (2026-12-21): kaikki rinnakkain korvaa laajan, ja kaksi ihmistä
rinnakkain näkyy kun he puhuvat päällekkäin tai vaihtavat vuoroa nopeasti.
Esikuva on Descriptin ja Riversiden puhujan mukaan vaihtuvat asettelut;
Final Cutiin sellaista ei löytynyt.

Nopea kerros, ei tiedostoja. ``augment`` lisää ruudukkoon virtuaaliset
kuvat, jolloin päätöskerroksen omat säännöt valitsevat ne: galleria on
kontekstikuva (siis laaja), pari on kahden kuva. ``resolve`` kääntää ne
takaisin oikeiksi kameroiksi: kulma on ensimmäisen paneelin lähikuva ja
``Segment.gallery`` kertoo ketkä näytetään rinnakkain. Kaikki päätöksen
jälkeinen koodi lukee raita-avaimia, joten virtuaalinen avain ei saa
vuotaa sinne.
"""

from __future__ import annotations

from dataclasses import replace
from itertools import combinations

import numpy as np

from .model import HOP, Segment

GALLERY_KEY = "@gallery"
PAIR_PREFIX = "@pair:"

# Yli neljä rinnakkain on 16:9-ruudussa alle 480 px leveitä suikaleita ja
# pystyssä alle 480 px korkeita kaistaleita: kasvot jäävät pieniksi. Silloin
# ei lisätä mitään, ja ohjelma on lähikuvia kuten ennenkin.
MAX_PANELS = 4

# Nopea vuoronvaihto: vähintään neljä peräkkäistä lähikuvaa (A B A B), kukin
# enintään kuusi sekuntia, vain kahden ihmisen välillä. Makua, ei mittausta:
# ``autolayout``in 12 s on yhden ihmisen puheenvuoro, ja puolet siitä on
# selvästi keskustelua. Lyhyempi sarja on kaksi vuoroa, ei vaihto.
EXCHANGE_SHOTS = 4
EXCHANGE_MAX = 6.0


def is_virtual(key: str) -> bool:
    return key == GALLERY_KEY or key.startswith(PAIR_PREFIX)


def _both(grid, covers) -> np.ndarray | None:
    """Missä jokaisen paneelin lähikuva on olemassa (``None`` = kaikkialla)."""
    out = None
    for index in covers:
        available = next((s.available for s in grid.shots
                          if s.covers == (index,) and not s.context), None)
        if available is None:
            continue
        out = available.copy() if out is None else out & available
    return out


def augment(grid):
    """Ruudukko virtuaalikuvineen, tai sama ruudukko kun niitä ei tarvita.

    Vain kun ympäristökuvaa ei ole ja jokaisella puhujalla on oma
    lähikuvansa: muuten jokin oikea kamera jo näyttää useamman ihmisen.
    """
    if not grid.shots or grid.context_key:
        return grid
    count = len(grid.speakers)
    singles = {s.covers[0] for s in grid.shots
               if len(s.covers) == 1 and not s.context}
    if count < 2 or count > MAX_PANELS or len(singles) < count:
        return grid
    if any(len(s.covers) > 1 for s in grid.shots):
        return grid
    from .decide import ShotLanes

    names = [sp.name for sp in grid.speakers]
    everyone = tuple(range(count))
    extra = [ShotLanes(GALLERY_KEY, " & ".join(names), everyone,
                       _both(grid, everyone), context=True)]
    if count >= 3:
        for pair in combinations(everyone, 2):
            extra.append(ShotLanes(
                f"{PAIR_PREFIX}{pair[0]},{pair[1]}",
                " & ".join(names[i] for i in pair), pair, _both(grid, pair)))
    return replace(grid, shots=[*grid.shots, *extra])


def _free(available, grid, start: float, end: float) -> bool:
    if available is None:
        return True
    lo = max(0, int(round((start - grid.program_start) / HOP)))
    hi = min(len(available), int(round((end - grid.program_start) / HOP)))
    return hi <= lo or bool(available[lo:hi].all())


def _exchanges(segments: list[Segment], grid) -> list[Segment]:
    """Nopea vaihto kahden ihmisen välillä yhdeksi parikuvaksi."""
    pairs = {frozenset(s.covers): s for s in grid.shots
             if is_virtual(s.key) and len(s.covers) == 2}
    if not pairs:
        return segments
    whose = {s.key: s.covers[0] for s in grid.shots
             if len(s.covers) == 1 and not s.context}
    edits = [grid.program_start + e for e in grid.edits]
    out: list[Segment] = []
    i = 0
    while i < len(segments):
        j, people = i, set()
        while j < len(segments):
            seg = segments[j]
            who = whose.get(seg.angle)
            if (who is None or seg.manual or seg.duration > EXCHANGE_MAX
                    or len(people | {who}) > 2):
                break
            people.add(who)
            j += 1
        if j - i >= EXCHANGE_SHOTS and len(people) == 2:
            start, end = segments[i].start, segments[j - 1].end
            shot = pairs.get(frozenset(people))
            # Lähteen oma leikkaus jää leikkaukseksi (``decide._respect_edits``).
            if (shot is not None and _free(shot.available, grid, start, end)
                    and not any(start < e < end for e in edits)):
                out.append(Segment(shot.key, shot.label, start, end))
                i = j
                continue
        out.append(segments[i])
        i += 1
    return out


def _seats(segments: list[Segment], grid) -> list[int]:
    """Puhujat paneelien järjestyksessä, sama koko jakson.

    Kolmesta keskellä istuu se, jonka lähikuvaa näytetään eniten. Lähikuvat
    ovat keskitettyjä, joten leikkaus hänen kuvansa ja gallerian välillä ei
    siirrä katsetta (Murch, *In the Blink of an Eye*, «eye trace»; Smith
    2012). Ruutuaika eikä puheaika, koska juuri näitä leikkauksia on eniten.
    Kahdella ja neljällä keskipaikkaa ei ole, ja järjestys pysyy.
    """
    order = list(range(len(grid.speakers)))
    if len(order) != 3:
        return order
    whose = {s.key: s.covers[0] for s in grid.shots
             if len(s.covers) == 1 and not s.context}
    shown = [0.0] * 3
    for seg in segments:
        if seg.angle in whose:
            shown[whose[seg.angle]] += seg.duration
    # Tasatilanteessa keskimmäinen jää paikalleen.
    host = max(order, key=lambda i: (round(shown[i], 3), i == 1))
    left, right = (i for i in order if i != host)
    return [left, host, right]


def resolve(segments: list[Segment], grid) -> list[Segment]:
    """Virtuaalikuvat oikeiksi kameroiksi ``Segment.gallery``n kanssa."""
    if not any(is_virtual(s.key) for s in grid.shots):
        return segments
    shots = {s.key: s for s in grid.shots}
    names = [sp.name for sp in grid.speakers]
    close = {sp.name: sp.close_key or "" for sp in grid.speakers}
    seats = _seats(segments, grid)
    out = []
    for seg in _exchanges(segments, grid):
        shot = shots.get(seg.angle)
        if shot is None or not is_virtual(seg.angle):
            out.append(seg)
            continue
        who = tuple(names[i] for i in seats if i in shot.covers)
        out.append(replace(seg, angle=close[who[0]], label=shot.label,
                           focus="", gallery=who))
    return out
