"""Leikkaussääntöjen hallitsija: kuka sijoitti leikkauksen ja missä järjestyksessä.

Jokainen leikkaus saa syyn (``Segment.rule``) siltä säännöltä joka sen paikan
päätti, ja järjestys on tässä yhdessä paikassa eikä kutsujen järjestyksessä.
Kun kaksi sääntöä osuu samaan kohtaan, pienemmän arvon sääntö voittaa: se
ajetaan ensin, ja heikompi näkee vain sen mitä vahvempi jätti.

Säännöt ovat kahta lajia. **Sijoittaja** (``PLACEMENT``) valitsee paikan.
**Vinouma** (``BIAS``) ei sijoita mitään vaan siirtää jo sijoitettua
leikkausta pienen ikkunan sisällä — tahdinapaisu on sellainen, ja se on
siksi viimeisenä. Vinouma ei koskaan koske leikkausta jonka sijoitti
merkitystä kantava sääntö (``carries_meaning``): puheenvuoro, mitattu liike,
mitattu reaktio, lähteen oma leikkaus, päätykuva tai käyttäjän valinta
valitsevat paikan aineistosta, ja sellaisen siirtäminen tahdin takia olisi
merkityksen vaihtamista rytmiin. Vinouma vain siistii sen leikkauksen jonka
paikan valitsi kello: pitkän puheenvuoron katkaisun ja vähimmäiskeston
lattiaan osuneen vaihdon.

Tämä moduuli on puhdasta logiikkaa: ei tiedostoja, ei ffmpegiä, ei
numpyä. ``decide.py`` kutsuu sitä päätöskerroksessa, jonka on pysyttävä
millisekunneissa.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from .model import Segment

PLACEMENT = "placement"
BIAS = "bias"

# Avaimet ovat vakioita eivätkä vapaita merkkijonoja: sama avain kulkee
# päätöksestä vientiin, käyttöliittymän selitteeseen ja testiin.
PROGRAMME = "programme"  # ohjelman alku ja loppu (päätykuvat)
MANUAL = "manual"  # käyttäjän oma kulmavalinta
SOURCE_EDIT = "source-edit"  # lähteen jatkuvuushyppy
CUT_ON_ACTION = "cut-on-action"  # mitattu liikehetki
DIALOGUE = "dialogue"  # puheenvuoron vaihto, J- tai L-siirrolla
VOICE = "voice"  # puheenvuoron alku ilman siirtoa
REACTION = "reaction"  # mitattu reaktiohetki pitkän puheenvuoron katkaisussa
LONG_TAKE = "long-take"  # pitkän puheenvuoron katkaisu kellon mukaan
MIN_SHOT = "min-shot"  # vähimmäiskeston lattian sijoittama vaihto
BEAT = "beat"  # vinouma: siirretty musiikkipohjan tahdille


@dataclass(frozen=True)
class Rule:
    """Yksi sääntö: arvo, laji ja se, kantavatko sen paikat merkitystä."""

    key: str
    rank: int
    kind: str
    carries_meaning: bool


#: Järjestys on ainoa paikka jossa se on kirjoitettu. Arvo 0 voittaa.
RULES: tuple[Rule, ...] = (
    Rule(PROGRAMME, 0, PLACEMENT, True),
    Rule(MANUAL, 1, PLACEMENT, True),
    Rule(SOURCE_EDIT, 2, PLACEMENT, True),
    Rule(CUT_ON_ACTION, 3, PLACEMENT, True),
    Rule(DIALOGUE, 4, PLACEMENT, True),
    Rule(VOICE, 5, PLACEMENT, True),
    Rule(REACTION, 6, PLACEMENT, True),
    Rule(LONG_TAKE, 7, PLACEMENT, False),
    Rule(MIN_SHOT, 8, PLACEMENT, False),
    Rule(BEAT, 9, BIAS, False),
)

RULE = {rule.key: rule for rule in RULES}
RANK = {rule.key: rule.rank for rule in RULES}

#: Ikkuna kummallekin puolelle iskua, iskuina. Puoli iskua on tahdin
#: tarkkuus jota kukaan ei kuule siirtymänä mutta jonka silmä näkee: 120
#: iskussa se on 0,25 s, eli vähemmän kuin yksi kuvan kesto.
BEAT_WINDOW = 0.5

#: Nopein ja hitain tahti jota säätimeksi hyväksytään. Alle 40 iskun
#: «tahti» on yleensä mittausvirhe ja yli 240 iskun tahdissa puolen iskun
#: ikkuna on lyhyempi kuin kaksi kuvaa.
BPM_MIN = 40.0
BPM_MAX = 240.0


def carries_meaning(key: str) -> bool:
    """Kantaako sääntö merkitystä, eli saako vinouma siirtää sen leikkausta?

    Tuntematon avain ei kanna: ilman sääntöä leikkauksen paikalle ei ole
    perustetta, ja tuntematonta paikkaa ei siirretä. Se on turvallisempi
    suunta kuin arvaaminen — siirretty leikkaus on muutos jonka käyttäjä
    näkee, siirtämätön ei.
    """
    rule = RULE.get(key)
    return bool(rule and rule.carries_meaning)


def snap_candidate(key: str) -> bool:
    """Saako tämä sääntö tulla tahdille siirretyksi."""
    rule = RULE.get(key)
    if rule is None or rule.kind != PLACEMENT or rule.carries_meaning:
        return False
    return key != BEAT


@dataclass(frozen=True)
class BeatGrid:
    """Musiikkipohjan tahtiruudukko ohjelma-ajassa.

    ``first_beat`` on ensimmäisen iskun aika ohjelman alusta: pohja alkaa
    ohjelman alusta, mutta sen oma ensimmäinen isku voi olla sen sisällä
    (hiljainen aloitus, pickup). ``window`` on ikkuna kummallekin puolelle
    iskua iskuina.
    """

    bpm: float
    first_beat: float = 0.0
    window: float = BEAT_WINDOW

    def __post_init__(self) -> None:
        if not (BPM_MIN <= self.bpm <= BPM_MAX):
            raise ValueError(f"tempo {self.bpm} is outside {BPM_MIN}-{BPM_MAX} bpm")

    @property
    def period(self) -> float:
        """Yhden iskun pituus sekunteina."""
        return 60.0 / self.bpm

    @property
    def window_seconds(self) -> float:
        """Kuinka kauas iskusta leikkaus saa siirtyä, sekunteina."""
        return self.window * self.period

    def nearest(self, at: float) -> float:
        """Lähimmän iskun aika ohjelma-ajassa."""
        index = round((at - self.first_beat) / self.period)
        return self.first_beat + index * self.period


def snap(segments: list[Segment], grid: BeatGrid, min_shot: float) -> list[Segment]:
    """Siirtää kellon sijoittamat leikkaukset lähimmälle tahdille.

    Siirto tehdään vain jos kumpikin puoli jää vähintään ``min_shot``
    pituiseksi: vähimmäiskesto on lujin lupaus jonka päätös antaa, eikä
    tahdin saa rikkoa sitä. Ensimmäistä rajaa ei siirretä — se on ohjelman
    alku eikä leikkaus — eikä jo tahdilla olevaa, joten kahdesti ajaminen
    ei muuta mitään.
    """
    if len(segments) < 2:
        return list(segments)
    window = grid.window_seconds
    out = list(segments)
    for i in range(1, len(out)):
        prev, cur = out[i - 1], out[i]
        if not snap_candidate(cur.rule):
            continue
        at = grid.nearest(cur.start)
        delta = at - cur.start
        if abs(delta) < 1e-9 or abs(delta) > window + 1e-9:
            continue
        if at - prev.start < min_shot - 1e-9 or cur.end - at < min_shot - 1e-9:
            continue
        out[i - 1] = replace(prev, end=at)
        out[i] = replace(cur, start=at, rule=BEAT)
    return out


def counts(segments: list[Segment]) -> dict[str, int]:
    """Montako leikkausta kukin sääntö sijoitti, järjestyksessä vahvin ensin.

    Ensimmäistä rajaa ei lasketa: ohjelman alku ei ole leikkaus, ja sen
    laskeminen saisi ``programme``n näyttämään säännöltä joka kilpailee
    muiden kanssa.
    """
    tally: dict[str, int] = {}
    for seg in segments[1:]:
        if seg.rule:
            tally[seg.rule] = tally.get(seg.rule, 0) + 1
    order = {rule.key: rule.rank for rule in RULES}
    return {key: tally[key] for key in sorted(tally, key=lambda k: order.get(k, 99))}
