"""Kynnys opitaan käsin vaimennetuista alueista.

Käyttäjä avaa istunnon Hindenburgissa, muokkaa alun minuutin tai pari ja
vaimentaa kohdat joissa kukaan ei puhu. Se on ainoa tieto siitä missä *tämän
mikin* raja puheen ja ei-puheen välillä on, ja sen antaa ihminen: oma korva
päättää, mikä on vuotoa, hengitystä tai huoneen hälyä. Ohjelma mittaa
vaimennettujen alueiden tason ja käyttää sitä kynnyksenä muualle istuntoon,
joten kynnystä ei tarvitse arvata.

**Tämä tiedosto on yksi tiedosto ja vain standardikirjastoa, tahallaan.** Se
ladataan sellaisenaan Colabiin colab-transcriben skriptin viereen, ja siellä ei
ole työtilaa. Kirjasto ei tiedä ``.nhsx``-tiedostoista eikä äänestä: se saa
raidat (``Track``) ja ``Source``n, joka vastaa kahteen kysymykseen — mitkä
sanat tiedostossa ovat, ja mikä taso on tietyllä välillä. Lukeminen ja purku
ovat kutsujan asia. ``test_the_library_imports_nothing_but_the_standard_
library`` vartioi tätä.

**Taso ei ole yksi luku.** Vaimennetussa alueessa on taustakohinaa, toisen
puhujan vuotoa — ja yskäisyjä, naurua, tuolin kolahduksia. Maksimi tai
keskiarvo antaisi yskäisyn tason, ja sen yli jäisi vain huutaminen. Siksi
kynnys on tason **korkea persentiili** (``PERCENTILE``): alueen tavallinen
yläpää, vuoto mukaan lukien, mutta harvinaiset piikit eivät. Persentiili
sietää piikkejä sen verran kuin niitä on alle 100 − ``PERCENTILE`` prosenttia
alueesta.

**Sama asteikko kuin sanalla.** Kynnystä verrataan sanan kohdalta mitattuun
tasoon, joten vaimennettu alue mitataan sanan mittaisilla ikkunoilla
(``WINDOW``), ei kaistaleilla joiden taso tarkoittaisi eri asiaa.

**Opittu kynnys tarkistetaan puhetta vasten.** Jos käyttäjä on vaimentanut
vahingossa puhetta, kynnys on puheen tasolla ja vaientaisi kaiken: liikaa
vaimennettu jakso on pahempi virhe kuin liian vähän vaimennettu. Kynnys, joka
ei jää selvästi vaimentamattomien sanojen tason alle
(``GUARD_DB``), hylätään ja sanotaan miksi, ja raita ajetaan tavallisella
säännöllä.

**Sidechain: kanavien välinen tieto.** Kaksi todistetta käyttäjän omista
merkinnöistä, kumpikin muokatulta ajalta (``horizon``: viimeisen vaimennetun
alueen loppu; sen jälkeen kaikki on vaimentamatta vain koska kukaan ei ole
vielä katsonut):

* Kun raita B on vaimennettu ja raita A puhuu samalla hetkellä, B:n taso on
  A:n vuotoa. Se on vahva merkki, ja sillä on kaksi käyttöä: B:n kynnys ei saa
  jäädä sen alle (harvinainen vuoto ei häviä persentiilissä, kun vuoto
  mitataan erikseen), ja A:n ja B:n välinen **ero** on vuodon ero.
* Kun B on vaimentamatta ja A puhuu samalla hetkellä, B:n sana on oikeaa
  puhetta — usea kanava voi puhua yhtä aikaa — ja sen ero A:han on se, mikä
  pitää päästää läpi. Sama koskee tasoa: vaimentamattoman sanan taso on
  päästettävä, joten kynnys ei saa olla sen yläpuolella.

Ero-raja asetetaan vuodon eron ja puheen eron väliin. Jos ne menevät
päällekkäin, raja menee puheen yläpuolelle ja syy kirjoitetaan: liikaa
vaimennettu on pahempi virhe kuin liian vähän vaimennettu.

**Ilman sanoja: klipit esimerkkeinä.** ``calibrate`` tarvitsee litteroinnin
(``Source.words``). Editori, jolla on vain klipit (väli tiedostossa, jonka
käyttäjä on vaimentanut tai jättänyt) ja tasoikkunat, käyttää
``calibrate_clips``ia: vaimennetut klipit antavat kynnyksen kuten ennenkin,
vaimentamattomat klipit puheen tason ja vartijan. Vaimentamaton klippi on
puhetta **taukoineen**, joten sen puheen taso on ikkunoiden yläneljännes
(``SPEECH_PERCENTILE_TRANSCRIPT``), ei alaneljännes: se olisi tauko. Kutsuja
antaa vain ``level`` ja ``missing``; sanoja ei kysytä.

**Kuka puhuu, opittuna (``Voice``).** Yksi desibeliraja olettaa että mikit
vuotavat toisiinsa samalla tavalla, eivätkä ne vuoda. Kun muokatulla ajalla on
tarpeeksi sanoja kummastakin lajista, jokaiselle raidalle sovitetaan pieni
logistinen malli: sanan taso ja paljonko se ylittää sen, mitä kunkin muun
mikin puhujasta kuuluisi tähän vuotona. Käyttäjän vaimennus on opetus: vaimennetun alueen sana ei ole tämän
mikin puhujan, vaimentamaton on. Raidat ovat toisistaan riippumattomia, joten
päällekkäinen puhe jää molemmille.

Ajatus on CleanSlate-ohjelmasta (https://github.com/Today20092/podcast-bleed-reducer,
MIT, Copyright (c) 2026 CleanSlate contributors): yksi L2-säännöllistetty
logistinen malli raitaa kohti, ihmisen merkitsemistä esimerkeistä, ylitys
odotetusta vuodosta, vakioidut piirteet ja kieltäytyminen huonosta opetuksesta. Koodi on oma: täällä yksikkö
on litteroitu sana eikä 32 ms:n kehys, eikä puheentunnistinta tai mikkien
välistä korrelaatiota ole.

Mitattu 2026-12-24 rakennetuilla kolmen mikin keskusteluilla (puhesynteesi,
huonekaiku, 7 min, kuusi arvontaa joita säädöissä ei käytetty, litterointi
kuulee 40 % muiden sanoista, muokattu alku 3 min). Päällekkäisistä omista
sanoista kadonnut / vuotosanoista läpi:

    vuoto            6 dB:n sääntö     opittu ero-raja    ``Voice``
    −20..−12 dB      14,3 % /  0,1 %   0,2 % / 54,5 %     0,2 % /  0,2 %
    −16..−6 dB       13,3 % /  9,3 %   1,2 % / 66,1 %     3,8 % /  0,9 %
    −10..−3 dB        9,7 % / 38,6 %   0,8 % / 77,2 %     8,5 % /  2,1 %
    vahvistus ±8 dB  20,0 % / 30,4 %   7,1 % / 66,2 %     6,1 % /  5,1 %
    liukuu +5 dB     10,1 % / 33,8 %   0,6 % / 86,2 %     1,2 % / 28,2 %

Yksin puhutuista sanoista ``Voice`` hukkasi enintään 0,2 %. Vuoto joka kasvaa
muokatun alun jälkeen (viimeinen rivi) on sen heikko kohta.

Oikealla, käsin muokatulla istunnolla mallia ei ole mitattu.

Muut tämän tiedoston luvut eivät ole mitattuja. Ne ovat makuarvoja
ja ensimmäisen oikean istunnon tarkistamatta: aja oppiminen istunnolla ja
katso lokista mitä raita sai.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from itertools import accumulate, pairwise
from math import exp, floor, isnan, log1p
from operator import itemgetter
from typing import Protocol

# Digitaalinen hiljaisuus on -inf, ja persentiili -inf:istä päästäisi minkä
# tahansa marginaalin kanssa kaiken läpi. Sama luku kuin speechmix.dsp.FLOOR_DB;
# tämä kirjasto ei tuo sitä, koska se ei saa tuoda mitään.
FLOOR_DB = -120.0

# Sanan mittainen ikkuna ja sen askel. Makuarvo: suomalainen sana on tyypillisesti
# kolmesta viiteen kymmenesosaan sekuntia, eikä sen pituutta ole mitattu.
WINDOW = 0.3
HOP = 0.15

# Kynnys on näin suuri osa vaimennettujen alueiden ikkunoista alle. 90 sietää
# piikkejä (yskäisy, nauru) jos ne ovat alle 10 % vaimennetusta ajasta.
# Makuarvo.
PERCENTILE = 90.0

# Varmuusvara persentiilin päälle, desibeleinä. Makuarvo.
MARGIN_DB = 1.0

# Alle tämän vaimennettua ääntä raidalta ei opita mitään: muutama sekunti on
# yksi yskäisy tai yksi hengitys, ei raidan tyypillinen taso. Makuarvo.
MIN_SECONDS = 3.0

# Kuinka monta vaimentamatonta sanaa mitataan puheen tasoksi, ja kuinka paljon
# kynnyksen pitää jäädä puheen tason alle. Makuarvot.
SPEECH_WORDS = 400
GUARD_DB = 3.0

# Puheen taso on muokatulla ajalla vaimentamatta jätettyjen sanojen hiljaisin
# neljännes (käyttäjä on kuullut ne ja jättänyt puheeksi). Jos niitä ei ole,
# taso mitataan litteroidusta alusta, jossa on kohinasanoja: 07 uutiset,
# Perttu, sanat 60–180 s mediaani −49 dBFS (kohina, puhe −25…−31) ja Olli
# 180–300 s −54 dBFS. Silloin hiljaisin neljännes on kohinaa ja kynnys
# (Perttu −38,7, Olli −43,9 dBFS) näytti olevan 'puheen tasolla'; yläneljännes
# on puhetta. Luvut ovat PR 57:n mittauksia, ei tässä uudelleen mitattu.
SPEECH_PERCENTILE_VETTED = 25.0
SPEECH_PERCENTILE_TRANSCRIPT = 75.0

# Peräkkäiset vaimennetut palat ovat yksi lohko: yksi puheenvuoro on voitu
# pätkiä moneen alueeseen. Rako alle tämän (s) ei erota lohkoja. Makuarvo.
BLOCK_GAP = 0.01

# Vuotokehyksiä (vaimennettu, toinen puhuu) pitää olla näin monta, jotta niistä
# lasketaan mitään. Makuarvo.
MIN_BLEED_FRAMES = 4

# Vaimentamattomia sanoja muokatulla ajalla pitää olla näin monta, jotta
# niistä lasketaan päästettävä taso ja puheen ero. Makuarvo.
MIN_SPEECH_WORDS = 3

# Persentiilit: vuodon ero (kovin vuoto = pienin ero, alin kymmenys) ja
# puheen ero (suurin ero = ylin kahdeskymmenesosa). Makuarvot.
BLEED_GAP_PERCENTILE = 10.0
SPEECH_GAP_PERCENTILE = 95.0

# Kuinka paljon alle vuodon eron raja asetetaan, kun puheen eroa ei ole
# mitattu, ja kuinka paljon yli puheen eron kun erot menevät päällekkäin.
# Makuarvot, desibeleinä.
GAP_MARGIN_DB = 2.0

# Kynnys jää tämän verran alle hiljaisimman päästettävän sanan. Makuarvo.
KEEP_MARGIN_DB = 0.5

# ``Voice``: sana on omaa puhetta kun malli antaa sille vähintään tämän. Alle
# puolikas, koska kadonnut puhe on pahempi virhe kuin läpi päässyt vuoto.
# Mitattu samanlaisilla keskusteluilla (−10..−3 dB, 3 min) ensimmäisellä
# piirrejoukolla, ennen odotettua vuotoa: 0,5 hukkasi 3,0 %
# omista sanoista ja päästi 3,9 % vuodosta, 0,3 1,6 % ja 6,2 %, 0,15 0,7 % ja
# 21,7 %.
VOICE_SHARE = 0.3

# Esimerkkisanoja kummastakin lajista vähintään näin monta. Vaimennetuista
# lasketaan vain ne, joiden aikana jokin muu mikki on kovempi: hiljaisuus ei
# kerro vuodosta. Makuarvo.
MIN_VOICE_WORDS = 10

# Malli hylätään, jos se ei toista edes omaa opetustaan: vähintään näin suuri
# osa vaimentamattomista sanoista jää ja vaimennetuista putoaa. Vaimentamattomien
# joukossa on aina vuotosanoja (kaksi puhuu yhtä aikaa), joten raja on kaukana
# sadasta. Makuarvo.
MIN_VOICE_FIT = 0.75

# Ylitys rajataan: kun sana on näin paljon odotetun vuodon yllä, se on omaa
# puhetta eikä lisä kerro enempää. Ilman rajaa yksin puhutut sanat (kymmeniä
# desibelejä yli) vetivät rajan niin ylös, että päällekkäisen puheen hiljaisempi
# puhuja putosi. Mitattu (−16..−6 dB, 3 min), päällekkäisistä omista sanoista
# kadonnut / vuodosta läpi: 8 dB 2,3 % / 1,4 %, 12 dB 3,9 % / 1,1 %, 20 dB
# 5,5 % / 0,8 %.
VOICE_EXCESS_CAP = 12.0

# Odotettu vuoto mikille josta ei ole tarpeeksi esimerkkejä: autoraffkatissa
# mitattu mediaani 12,8 dB pyöristettynä. Esimerkkien määrä on makuarvo.
UNKNOWN_LEAK_DB = 12.0
MIN_LEAK_WORDS = 5

# Säännöllistys on CleanSlaten arvo (0,01 keskitappiosta). Tasoja rajataan
# alhaalta, jottei digitaalinen hiljaisuus venytä asteikkoa (makuarvo).
VOICE_L2 = 0.01
VOICE_FLOOR_DB = -80.0
VOICE_STEPS = 50

# Klipeistä oppiessa vaimentamattomia ikkunoita pitää olla näin monta, jotta
# puheen taso lasketaan ja vartija toimii: kuusi ikkunaa on noin sekunti
# (WINDOW + 5 × HOP = 1,05 s). Makuarvo, ei mitattu.
MIN_SPEECH_WINDOWS = 6

__all__ = [
    "BLEED_GAP_PERCENTILE", "BLOCK_GAP", "FLOOR_DB", "GAP_MARGIN_DB", "GUARD_DB", "HOP",
    "KEEP_MARGIN_DB", "MARGIN_DB", "MIN_BLEED_FRAMES", "MIN_SECONDS",
    "MIN_SPEECH_WINDOWS", "MIN_SPEECH_WORDS", "MIN_VOICE_FIT", "MIN_VOICE_WORDS",
    "PERCENTILE", "SPEECH_GAP_PERCENTILE",
    "SPEECH_PERCENTILE_TRANSCRIPT", "SPEECH_PERCENTILE_VETTED", "SPEECH_WORDS",
    "VOICE_SHARE", "WINDOW", "Calibration", "Clip", "Levels", "Region", "RegionLookup",
    "Source", "Track", "Voice",
    "calibrate", "calibrate_clips", "horizon", "percentile",
]


@dataclass(frozen=True)
class Region:
    """Alue raidalla. ``start`` ja ``length`` ovat aikajanaa, ``offset`` tiedoston aikaa."""

    ref: str
    start: float
    length: float
    offset: float
    muted: bool = False

    @property
    def end(self) -> float:
        return self.start + self.length


@dataclass
class Track:
    name: str
    regions: list[Region]


@dataclass(frozen=True)
class Clip:
    """Esimerkki ilman aikajanaa: väli tiedostossa ``ref`` (tiedoston aikaa, s)."""

    ref: str
    start: float
    end: float
    muted: bool = False


class Levels(Protocol):
    """Klipeistä oppimiseen riittää tämä: taso välillä, ei sanoja."""

    def level(self, ref: str, start: float, end: float) -> float | None:
        """Taso desibeleinä tiedoston ajassa, tai ``None`` kun ääntä ei ole."""

    def missing(self) -> bool:
        """Puuttuiko jokin äänitiedosto (selittää tyhjän tuloksen)."""


class Source(Protocol):
    """Kutsujan puoli: sanat ja tasot, jotka kirjasto ottaa annettuna."""

    def words(self, ref: str) -> list[tuple[float, float]]:
        """Tiedoston ``ref`` sanat: ``(alku, pituus)`` tiedoston aikaa."""

    def level(self, ref: str, start: float, end: float) -> float | None:
        """Taso desibeleinä tiedoston ajassa, tai ``None`` kun ääntä ei ole."""

    def missing(self) -> bool:
        """Puuttuiko jokin äänitiedosto (selittää tyhjän tuloksen)."""


def _voice_features(
    mine: float, others: list[float | None], leaks: tuple[float, ...]
) -> list[float]:
    """Taso, ylitys jokaisen muun mikin odotetusta vuodosta ja niistä pienin.

    Mittaamaton mikki on kuin hiljainen: tiedon puute ei saa viedä sanaa.
    """
    mine = max(mine, VOICE_FLOOR_DB)

    def excess(level: float | None, leak: float) -> float:
        if level is None:
            return VOICE_EXCESS_CAP
        over = mine - (max(level, VOICE_FLOOR_DB) - leak)
        return max(-VOICE_EXCESS_CAP, min(VOICE_EXCESS_CAP, over))

    over = [excess(level, leak) for level, leak in zip(others, leaks, strict=True)]
    return [mine, *over, min(over)]


def _leaks(count: int, muted: list[tuple]) -> tuple[float, ...]:
    """Kuinka paljon hiljempaa kukin muu kuuluu tähän mikkiin kuin omaansa, dB.

    Mediaani vaimennetuista sanoista joiden aikana juuri se mikki on kovin.
    """
    gaps: list[list[float]] = [[] for _ in range(count)]
    for mine, others in muted:
        heard = [(level, k) for k, level in enumerate(others) if level is not None]
        if heard and max(heard)[0] > mine:
            level, k = max(heard)
            gaps[k].append(level - mine)
    return tuple(
        percentile(g, 50.0) if len(g) >= MIN_LEAK_WORDS else UNKNOWN_LEAK_DB for g in gaps
    )


def _sigmoid(z: float) -> float:
    return 1.0 / (1.0 + exp(-max(-60.0, min(60.0, z))))


@dataclass(frozen=True)
class Voice:
    """Yhden raidan malli: onko sana tämän mikin puhujan."""

    others: tuple[str, ...]            # muiden raitojen nimet, piirteiden järjestys
    leaks: tuple[float, ...]           # kunkin odotettu vuoto tähän mikkiin, dB
    means: tuple[float, ...]
    scales: tuple[float, ...]          # 0 = piirre ei vaihdellut, ei käytössä
    weights: tuple[float, ...]
    bias: float
    own_words: int = 0                 # opetuksen vaimentamattomat sanat
    muted_words: int = 0

    def share(self, mine: float, others: dict[str, float | None]) -> float:
        """0–1. Raitojen luvut eivät summaudu yhteen: kaksi voi puhua."""
        row = _voice_features(mine, [others.get(name) for name in self.others], self.leaks)
        return _sigmoid(self.bias + sum(
            w * (x - m) / s
            for x, m, s, w in zip(row, self.means, self.scales, self.weights, strict=True)
            if s
        ))

    def owns(self, mine: float, others: dict[str, float | None]) -> bool:
        return self.share(mine, others) >= VOICE_SHARE


def _solve(matrix: list[list[float]], right: list[float]) -> list[float]:
    """Gaussin eliminointi. Matriisi on symmetrinen ja positiivinen (L2)."""
    n = len(right)
    rows = [[*row, value] for row, value in zip(matrix, right, strict=True)]
    for i in range(n):
        pivot = max(range(i, n), key=lambda k: abs(rows[k][i]))
        rows[i], rows[pivot] = rows[pivot], rows[i]
        for k in range(i + 1, n):
            factor = rows[k][i] / rows[i][i]
            for j in range(i, n + 1):
                rows[k][j] -= factor * rows[i][j]
    out = [0.0] * n
    for i in reversed(range(n)):
        out[i] = (rows[i][n] - sum(rows[i][j] * out[j] for j in range(i + 1, n))) / rows[i][i]
    return out


def _fit_logistic(rows: list[list[float]], own: list[bool]) -> list[float]:
    """Newtonin askeleet, puolitettuina kunnes tappio pienenee.

    Rivit on jo vakioitu; viimeinen paino on vakio, jota ei säännöllistetä
    (pieni luku pitää matriisin kääntyvänä).
    """
    count = len(rows)
    full = [[*row, 1.0] for row in rows]
    size = len(full[0])
    ridge = [VOICE_L2] * (size - 1) + [1e-9]

    def loss(w: list[float]) -> float:
        total = 0.0
        for row, y in zip(full, own, strict=True):
            z = sum(a * b for a, b in zip(row, w, strict=True))
            total += max(z, 0.0) - (z if y else 0.0) + log1p(exp(-abs(z)))
        return total / count + sum(r * a * a for r, a in zip(ridge, w, strict=True)) / 2

    weights = [0.0] * size
    best = loss(weights)
    for _step in range(VOICE_STEPS):
        gradient = [r * w for r, w in zip(ridge, weights, strict=True)]
        hessian = [[ridge[i] if i == j else 0.0 for j in range(size)] for i in range(size)]
        for row, y in zip(full, own, strict=True):
            p = _sigmoid(sum(a * b for a, b in zip(row, weights, strict=True)))
            miss, curve = (p - y) / count, p * (1 - p) / count
            for i, a in enumerate(row):
                gradient[i] += miss * a
                for j in range(size):
                    hessian[i][j] += curve * a * row[j]
        move = _solve(hessian, gradient)
        scale = 1.0
        while scale > 1e-4:
            tried = [w - scale * m for w, m in zip(weights, move, strict=True)]
            value = loss(tried)
            if value < best:
                break
            scale /= 2
        else:
            break
        done = best - value < 1e-10
        weights, best = tried, value
        if done:
            break
    return weights


def _learn_voice(
    names: tuple[str, ...], own: list[tuple], muted: list[tuple]
) -> tuple[Voice | None, str]:
    """Malli sanoista ``(oma taso, muiden tasot)``, tai ``None`` ja syy."""
    if not names:
        return None, "yksi raita: ei mihin verrata"
    leaked = sum(
        1 for mine, others in muted if any(o is not None and o > mine for o in others)
    )
    if len(own) < MIN_VOICE_WORDS or leaked < MIN_VOICE_WORDS:
        return None, (f"esimerkkejä liian vähän: {len(own)} vaimentamatonta sanaa, "
                      f"{leaked} vaimennettua toisen puhuessa, "
                      f"kumpiakin vähintään {MIN_VOICE_WORDS}")
    leaks = _leaks(len(names), muted)
    rows = [_voice_features(mine, list(others), leaks) for mine, others in (*own, *muted)]
    labels = [True] * len(own) + [False] * len(muted)
    columns = list(zip(*rows, strict=True))
    means = [sum(c) / len(c) for c in columns]
    scales = [
        (sum((x - m) ** 2 for x in c) / len(c)) ** 0.5
        for c, m in zip(columns, means, strict=True)
    ]
    scales = [s if s > 1e-6 else 0.0 for s in scales]
    standard = [
        [(x - m) / s if s else 0.0 for x, m, s in zip(row, means, scales, strict=True)]
        for row in rows
    ]
    *weights, bias = _fit_logistic(standard, labels)
    voice = Voice(names, leaks, tuple(means), tuple(scales), tuple(weights), bias,
                  len(own), len(muted))
    others_of = [dict(zip(names, others, strict=True)) for _mine, others in (*own, *muted)]
    kept = [voice.owns(mine, others) for (mine, _), others in
            zip((*own, *muted), others_of, strict=True)]
    stays = sum(kept[: len(own)]) / len(own)
    drops = 1 - sum(kept[len(own):]) / len(muted)
    if min(stays, drops) < MIN_VOICE_FIT:
        return None, (f"vaimennetut ja vaimentamattomat sanat eivät erotu toisistaan "
                      f"({100 * stays:.0f} % omista jäisi, {100 * drops:.0f} % "
                      "vaimennetuista putoaisi)")
    return voice, ""


@dataclass
class Calibration:
    """Yhden raidan opittu kynnys ja ero-raja, tai syy miksi niitä ei ole."""

    threshold: float | None = None   # dBFS sanan ikkunassa; ``None`` = ei opittu
    muted_seconds: float = 0.0
    frames: int = 0
    speech_level: float | None = None
    reason: str = ""
    # Sidechain: kuinka monta desibeliä kovimman toisen raidan alle sana saa
    # jäädä ja olla silti puhetta. ``None`` = ei opittu, käytetään oletusta.
    dominance: float | None = None
    bleed_gap: float | None = None     # vuodon ero, alin kymmenys
    speech_gap: float | None = None    # yhtäaikaisen puheen ero, ylin 5 %
    bleed_frames: int = 0
    gap_note: str = ""
    # Selitys sille, että kynnys laskettiin pienemmäksi kuin vaimennetusta
    # ajasta: päästettävä sana oli sen alla.
    clamp_note: str = ""
    # Vain ``calibrate_clips``: vaimentamattomien ikkunoiden määrä ja se osuus
    # niistä, joka on kynnyksen yläpuolella (``None`` = ei vaimentamattomia).
    unmuted_frames: int = 0
    kept_share: float | None = None
    # Malli siitä onko sana tämän mikin puhujan, tai ``None`` ja syy. Kun malli
    # on, se korvaa sekä kynnyksen että ero-rajan.
    voice: Voice | None = None
    voice_note: str = ""


def percentile(values: list[float], q: float) -> float:
    """Lineaarisesti interpoloitu persentiili, sama luku kuin ``numpy.percentile``.

    Kirjoitettu itse, koska kirjasto ei saa tuoda numpya (ks. moduulin
    dokumentti); ``test_the_percentile_is_numpys`` vertaa sitä numpyyn.
    """
    ordered = sorted(values)
    k = (len(ordered) - 1) * q / 100.0
    lower = floor(k)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (k - lower)


def horizon(tracks: list[Track]) -> float:
    """Muokattu aika: viimeisen vaimennetun alueen loppu ohjelma-aikajanalla."""
    return max((r.end for t in tracks for r in t.regions if r.muted), default=0.0)


def _region_at(regions: list[Region], programme_time: float) -> Region | None:
    """Alue joka on tällä raidalla kyseisellä hetkellä, tai ``None``."""
    for region in regions:
        if region.start <= programme_time < region.end:
            return region
    return None


class RegionLookup:
    """``_region_at`` hakemistosta: ensimmäinen alue joka kattaa hetken.

    ``reach[i]`` on suurin loppu alueista ``0…i``. Ensimmäinen kohta jossa se
    ylittää hetken on ensimmäinen alue joka loppuu hetken jälkeen; jos sekin
    alkaa vasta myöhemmin, hetkeä ei kata mikään, koska alut ovat järjestyksessä.
    Alueet saavat siis mennä päällekkäin. Leikatussa raidassa ne menevät:
    ``start + length`` on liukulukuna usein hiuksenhienosti yli seuraavan alun.

    Järjestämätön tai NaN-arvoinen syöte käydään läpi alusta loppuun.
    """

    def __init__(self, regions: list[Region]):
        self.regions = regions
        self.reach: list[float] | None = None
        ends = [r.end for r in regions]
        if (len(regions) > 1 and all(a.start <= b.start for a, b in pairwise(regions))
                and not any(isnan(end) for end in ends)):
            self.reach = list(accumulate(ends, max))

    def at(self, point: float) -> Region | None:
        if self.reach is None:
            return _region_at(self.regions, point)
        index = bisect_right(self.reach, point)
        if index < len(self.regions) and self.regions[index].start <= point:
            return self.regions[index]
        return None


def _muted_blocks(regions: list[Region]) -> list[tuple[float, float]]:
    """Vaimennetut alueet lohkoina ``(alku, pituus)``: vierekkäiset yhdistetty."""
    spans = sorted((r.start, r.end) for r in regions if r.muted)
    blocks: list[list[float]] = []
    for start, end in spans:
        if blocks and start <= blocks[-1][1] + BLOCK_GAP:
            blocks[-1][1] = max(blocks[-1][1], end)
        else:
            blocks.append([start, end])
    return [(a, b - a) for a, b in blocks]


def _windows(start: float, length: float):
    if length < 0.1:
        return
    if length <= WINDOW:
        yield start, start + length
        return
    t = start
    while t + WINDOW <= start + length + 1e-9:
        yield t, t + WINDOW
        t += HOP


class _Words:
    """Tiedoston sanat kerran: sama tiedosto on aikajanalla usein monta kertaa."""

    def __init__(self, source: Source):
        self.source = source
        self._by_ref: dict[str, list[tuple[float, float]]] = {}
        self._sorted: dict[str, bool] = {}

    def of(self, ref: str) -> list[tuple[float, float]]:
        if ref not in self._by_ref:
            self._by_ref[ref] = list(self.source.words(ref))
        return self._by_ref[ref]

    def in_region(self, region: Region):
        """Alueeseen osuvat sanat: ``(tiedostoaika, pituus, alku, loppu)`` aikajanalla.

        Sanan loppu leikataan alueen loppuun. Alueen ulkopuolelle jäävä osa ei
        ole olemassa aikajanalla.
        """
        seen = region.ref in self._by_ref
        words = self.of(region.ref)
        lower = region.offset
        upper = lower + region.length
        # Yhdelle alueelle riittää läpikäynti. Toisella haulla tarkistetaan
        # järjestys kerran. Järjestämätön syöte käsitellään alkuperäisessä
        # järjestyksessään (myös NaN-alkuajat säilyttävät vanhan käytöksen).
        if seen and region.ref not in self._sorted:
            self._sorted[region.ref] = (
                len(words) != 1 or not isnan(words[0][0])
            ) and all(a[0] <= b[0] for a, b in pairwise(words))
        if self._sorted.get(region.ref) and not (isnan(lower) or isnan(upper)):
            key = itemgetter(0)
            first = bisect_left(words, lower, key=key)
            last = bisect_left(words, upper, key=key)
            words = words[first:last]
        for ws, wl in words:
            if ws < lower or ws >= upper:
                continue
            start = region.start + (ws - region.offset)
            end = min(region.end, start + wl)
            if end <= start:
                continue
            yield ws, wl, start, end


def calibrate(tracks: list[Track], source: Source) -> dict[str, Calibration]:
    """Raita -> opittu kynnys ja ero-raja. Raidalla jolla ei ole opittavaa on syy.

    Kutsujan on pidettävä kaikki äänet saatavilla koko laskennan ajan: jokaisen
    ikkunan kohdalla verrataan myös muita raitoja, ja jos ``source`` purkaa
    äänen uudestaan joka haulla (kahden tiedoston välimuisti, kolme raitaa),
    jokainen haku maksaa tunnin äänen purun.
    """
    words = _Words(source)
    regions = {t.name: sorted(t.regions, key=lambda r: r.start) for t in tracks}
    region_lookup = {name: RegionLookup(spans) for name, spans in regions.items()}
    edited = horizon(tracks)

    unmuted: dict[str, list[tuple[float, float]]] = {}
    starts: dict[str, list[float]] = {}
    for track in tracks:
        found = []
        for region in regions[track.name]:
            if region.muted:
                continue
            for _ws, _wl, start, end in words.in_region(region):
                if start < edited:
                    found.append((start, end))
        unmuted[track.name] = sorted(found)
        starts[track.name] = [w[0] for w in unmuted[track.name]]

    def level_at(name: str, begin: float, end: float) -> float | None:
        region = region_lookup[name].at(begin)
        if region is None:
            return None
        file_start = region.offset + (begin - region.start)
        level = source.level(region.ref, file_start, file_start + (end - begin))
        return None if level is None else max(level, FLOOR_DB)

    def active(name: str, begin: float, end: float) -> bool:
        """Osuuko jokin sana ikkunaan ``[begin, end)``."""
        low = bisect_left(starts[name], begin - 1.0)       # sanat ovat alle sekunnin
        high = bisect_right(starts[name], end)
        return any(a < end and b > begin for a, b in unmuted[name][low:high])

    def loudest_other(own: str, begin: float, end: float) -> float | None:
        found = None
        for other in tracks:
            if other.name == own or not active(other.name, begin, end):
                continue
            level = level_at(other.name, begin, end)
            if level is not None and (found is None or level > found):
                found = level
        return found

    def speech_levels(name: str) -> list[float]:
        """Vaimentamattomien alueiden ensimmäisten sanojen tasot."""
        levels: list[float] = []
        for region in regions[name]:
            if region.muted:
                continue
            for ws, wl, _start, _end in words.in_region(region):
                level = source.level(region.ref, ws, ws + wl)
                if level is None:
                    continue
                levels.append(max(level, FLOOR_DB))
                if len(levels) >= SPEECH_WORDS:
                    return levels
        return levels

    def examples(name: str, muted: bool) -> list[tuple]:
        """Muokatun ajan sanat: ``(oma taso, muiden tasot)``."""
        rows = []
        for region in regions[name]:
            if region.muted != muted:
                continue
            for _ws, _wl, start, end in words.in_region(region):
                mine = level_at(name, start, end) if start < edited else None
                if mine is not None:
                    rows.append((mine, tuple(
                        level_at(o.name, start, end) for o in tracks if o.name != name)))
        return rows

    out: dict[str, Calibration] = {}
    for track in tracks:
        name = track.name
        found = Calibration()
        found.voice, found.voice_note = _learn_voice(
            tuple(t.name for t in tracks if t.name != name),
            examples(name, muted=False), examples(name, muted=True))
        muted_levels: list[float] = []
        bleed_levels: list[float] = []
        bleed_gaps: list[float] = []
        for block_start, block_length in _muted_blocks(regions[name]):
            found.muted_seconds += block_length
            for begin, end in _windows(block_start, block_length):
                mine = level_at(name, begin, end)
                if mine is None:
                    continue
                muted_levels.append(mine)
                other = loudest_other(name, begin, end)
                if other is not None:
                    bleed_levels.append(mine)
                    bleed_gaps.append(other - mine)
        found.frames = len(muted_levels)
        found.bleed_frames = len(bleed_gaps)

        if not muted_levels:
            found.reason = ("ääntä ei löytynyt" if source.missing()
                            else "ei käsin vaimennettuja alueita")
            out[name] = found
            continue
        if found.muted_seconds < MIN_SECONDS:
            found.reason = (f"vaimennettua ääntä vain {found.muted_seconds:.1f} s — "
                            f"liian vähän, vähintään {MIN_SECONDS:.0f} s")
            out[name] = found
            continue

        # Päästettävä tieto kerätään ennen kynnystä, koska ero-raja ei saa
        # riippua siitä onnistuiko kynnys: kaksi eri todistetta.
        passable: list[float] = []
        speech_gaps: list[float] = []
        for begin, end in unmuted[name]:
            mine = level_at(name, begin, end)
            if mine is None:
                continue
            passable.append(mine)
            other = loudest_other(name, begin, end)
            if other is not None:
                speech_gaps.append(other - mine)

        if len(bleed_gaps) >= MIN_BLEED_FRAMES:
            found.bleed_gap = percentile(bleed_gaps, BLEED_GAP_PERCENTILE)
            if len(speech_gaps) >= MIN_SPEECH_WORDS:
                found.speech_gap = percentile(speech_gaps, SPEECH_GAP_PERCENTILE)
                if found.speech_gap < found.bleed_gap:
                    found.dominance = (found.speech_gap + found.bleed_gap) / 2
                else:
                    found.dominance = found.speech_gap + GAP_MARGIN_DB / 2
                    found.gap_note = (
                        f"vuodon ({found.bleed_gap:.1f} dB) ja puheen "
                        f"({found.speech_gap:.1f} dB) erot eivät erotu — raja "
                        "puheen yläpuolella")
            else:
                found.dominance = found.bleed_gap - GAP_MARGIN_DB

        threshold = percentile(muted_levels, PERCENTILE) + MARGIN_DB
        if len(bleed_levels) >= MIN_BLEED_FRAMES:
            # Vuoto mitataan erikseen: harvinainen vuoto ei näy koko vaimennetun
            # ajan persentiilissä, mutta se on juuri se mitä kynnyksen pitää
            # estää.
            threshold = max(threshold, percentile(bleed_levels, PERCENTILE) + MARGIN_DB)

        if len(passable) >= MIN_SPEECH_WORDS:
            found.speech_level = percentile(passable, SPEECH_PERCENTILE_VETTED)
        else:
            speech = speech_levels(name)
            if speech:
                found.speech_level = percentile(speech, SPEECH_PERCENTILE_TRANSCRIPT)
        if found.speech_level is not None and threshold >= found.speech_level - GUARD_DB:
            found.reason = (
                f"vaimennettujen alueiden taso ({threshold:.1f} dBFS) on puheen "
                f"tasolla ({found.speech_level:.1f} dBFS) — vaimennettiinko puhetta?")
            out[name] = found
            continue

        # Päästettävä on päästettävä: muokatulla ajalla vaimentamatta jätetty
        # sana on käyttäjän oma päätös, eikä kynnys saa jäädä sen yläpuolelle.
        if len(passable) >= MIN_SPEECH_WORDS:
            ceiling = min(passable) - KEEP_MARGIN_DB
            if threshold > ceiling:
                found.clamp_note = (
                    f"kynnys {threshold:.1f} → {ceiling:.1f} dBFS: vaimentamatta "
                    "jätetty sana on sen alla")
                threshold = ceiling
        found.threshold = threshold
        out[name] = found
    return out


def _clip_level(levels: Levels, ref: str, begin: float, end: float) -> float | None:
    level = levels.level(ref, begin, end)
    return None if level is None else max(level, FLOOR_DB)


def calibrate_clips(clips: list[Clip], levels: Levels) -> Calibration:
    """Kynnys vaimennetuista klipeistä, puheen taso ja vartija vaimentamattomista.

    Sama sääntö kuin ``calibrate``: kynnys on vaimennettujen ikkunoiden
    ``PERCENTILE`` plus ``MARGIN_DB``; liian vähän vaimennettua ääntä ei opeta
    mitään; kynnys joka ei jää ``GUARD_DB`` vaimentamattomien klippien tason
    alle hylätään (vaimennettiinko puhetta?). Erona ei kysytä sanoja, ja
    vartija toimii vasta kun vaimentamattomia ikkunoita on
    ``MIN_SPEECH_WINDOWS``. Ei ero-rajaa eikä katto-leikkausta: ne tarvitsevat
    sanoja ja toisia raitoja.
    """
    found = Calibration()
    by_ref: dict[str, list[Region]] = {}
    for clip in clips:
        if clip.muted and clip.end > clip.start:
            by_ref.setdefault(clip.ref, []).append(
                Region(clip.ref, clip.start, clip.end - clip.start, clip.start, muted=True)
            )
    muted_levels: list[float] = []
    for ref, regions in by_ref.items():
        for block_start, block_length in _muted_blocks(regions):
            found.muted_seconds += block_length
            for begin, end in _windows(block_start, block_length):
                mine = _clip_level(levels, ref, begin, end)
                if mine is not None:
                    muted_levels.append(mine)
    found.frames = len(muted_levels)

    if not muted_levels:
        found.reason = ("ääntä ei löytynyt" if levels.missing()
                        else "ei käsin vaimennettuja alueita")
        return found
    if found.muted_seconds < MIN_SECONDS:
        found.reason = (f"vaimennettua ääntä vain {found.muted_seconds:.1f} s — "
                        f"liian vähän, vähintään {MIN_SECONDS:.0f} s")
        return found

    kept: list[float] = []
    for clip in clips:
        if clip.muted or clip.end <= clip.start:
            continue
        for begin, end in _windows(clip.start, clip.end - clip.start):
            level = _clip_level(levels, clip.ref, begin, end)
            if level is not None:
                kept.append(level)
    found.unmuted_frames = len(kept)

    threshold = percentile(muted_levels, PERCENTILE) + MARGIN_DB
    if len(kept) >= MIN_SPEECH_WINDOWS:
        found.speech_level = percentile(kept, SPEECH_PERCENTILE_TRANSCRIPT)
        found.kept_share = sum(1 for level in kept if level >= threshold) / len(kept)
        if threshold >= found.speech_level - GUARD_DB:
            found.reason = (
                f"vaimennettujen alueiden taso ({threshold:.1f} dBFS) on puheen "
                f"tasolla ({found.speech_level:.1f} dBFS) — vaimennettiinko puhetta?")
            return found
    found.threshold = threshold
    return found
