"""Projektikohtaiset asetukset.

Tallennetaan JSONina lähde-XML:n viereen, jotta seuraava jakso alkaa edellisen
asetuksilla. Avaimena on median tiedostonimi, ei XML:n resurssi-id, koska id:t
vaihtuvat joka viennillä.
"""

from __future__ import annotations

import glob
import json
import math
import os
import time
from dataclasses import dataclass, field

from .layout import LAYOUT_TAGS
from .model import (
    LONGTAKE_RETURN,
    OVERLAP_WIDE,
    RHYTHM_CUSTOM,
    RHYTHM_PRESETS,
    ROLE_CLOSE,
    ROLE_GROUP,
    ROLE_SHOT,
    ROLE_WIDE,
    AudioSettings,
    Globals,
    TrackConfig,
)
from .overlays import inserts_from_json
from .package import PackageSettings
from .program_range import encode_time

FORMAT_VERSION = 2

# Viennin nimen tunnus. Sama vakio molemmissa suunnissa, jotta valmiit
# leikkaukset eivät päädy tarjolle uudeksi lähteeksi.
OUTPUT_SUFFIX = "-cut"

# Aiemmat tunnukset. Näihin ei kirjoiteta, mutta ne tunnistetaan omiksi
# viennneiksi: levyllä on jo `-leikattu`-tiedostoja, eikä tunnuksen
# vaihtuminen saa tehdä niistä yhtäkkiä kelvollisia lähteitä.
LEGACY_OUTPUT_SUFFIXES = ("-leikattu",)


SETTINGS_SUFFIX = ".autoraffkat.json"
BUNDLE_EXT = ".fcpxmld"
BUNDLE_INNER = "Info.fcpxml"


def _has_upward_component(path: str) -> bool:
    """Palauttaa True, jos polussa on hakemistoon ylospain suuntaava osa (..).

    Kayttajan antama polku (HTTP-pyynnosta tullut xml_path) ei saa karata
    aiotusta kohteesta hakemistoon ylospain suuntaavan osan avulla. Sama
    tarkistus on pick.py:_has_upward_component; se toistetaan tamaankin
    moduuliin, jotta project.py on itsessaan turvallinen riippumatta
    kutsuvan puolen siistimisesta (CodeQL py/path-injection, project.py:205).
    """
    return ".." in path.replace("\\", "/").split("/")


def derived_base(xml_path: str) -> str:
    """Tähän lähteeseen kuuluvien tiedostojen kantanimi ilman päätettä.

    ``.fcpxmld`` on Final Cutin oma paketti. Sen sisään ei kirjoiteta mitään:
    paketti kuuluu Final Cutille, ja sen sisältö voi vaihtua viennin mukana.
    Johdetut tiedostot menevät paketin **viereen** ja saavat paketin nimen,
    joka on muutenkin luettavampi kuin ``Info``.
    """
    if _has_upward_component(xml_path):
        raise ValueError(
            f"polku ei saa sisaltaa hakemistoon ylospain suuntaavaa osaa: {xml_path!r}"
        )
    path = os.path.abspath(xml_path)
    folder = os.path.dirname(path)
    if os.path.basename(path) == BUNDLE_INNER and folder.endswith(BUNDLE_EXT):
        return folder[: -len(BUNDLE_EXT)]
    return os.path.splitext(path)[0]


def settings_path(xml_path: str) -> str:
    """Asetustiedoston polku: ``jakso.fcpxml`` -> ``jakso.autoraffkat.json``."""
    return f"{derived_base(xml_path)}{SETTINGS_SUFFIX}"


def legacy_settings_path(xml_path: str) -> str:
    """Vanha sijainti paketin sisällä. Luetaan, ei kirjoiteta."""
    if _has_upward_component(xml_path):
        raise ValueError(
            f"polku ei saa sisaltaa hakemistoon ylospain suuntaavaa osaa: {xml_path!r}"
        )
    return f"{os.path.splitext(os.path.abspath(xml_path))[0]}{SETTINGS_SUFFIX}"


def _seconds(value: float) -> str:
    """Sekuntiluku nimeen: ``3.0`` -> ``3s``, ``2.5`` -> ``2.5s``.

    Piste desimaalierottimena kielestä riippumatta. Tiedostonimi jää levylle
    pidemmäksi aikaa kuin käyttöliittymän kieliasetus, eikä sama leikkaus saa
    saada eri nimeä sen mukaan kummalla kielellä ohjelma sattui olemaan auki.
    """
    return f"{value:g}s"


def name_tag(settings: ProjectSettings) -> str:
    """Viennin nimeen tuleva tiiviste säätimistä, tai ``""``.

    Samasta jaksosta syntyy silmukan aikana monta leikkausta, ja Final Cutin
    selaimessa niistä näkyy vain nimi: ``jakso-cut`` ja ``jakso-cut v2`` eivät
    kerro kumpi niistä oli se nopea.

    Mukaan tulee rytmi aina, koska se on se mitä nimestä haetaan, ja muut
    säätimet vain kun ne poikkeavat oletuksesta. Muuten jokaisessa nimessä
    lukisi sama rivi sanoja eikä yksikään erottuisi.
    """
    g = settings.globals
    if not g.name_tags:
        return ""
    rhythm = g.rhythm if g.rhythm in RHYTHM_PRESETS else RHYTHM_CUSTOM
    parts = [rhythm]
    # Paketti poikkeustilassa: sama sääntö kuin muilla, vain oletuksesta
    # poikkeava kuuluu nimeen.
    pk = settings.package
    if (
        pk.intro.mode != "off"
        or pk.outro.mode != "off"
        or pk.credits.mode != "off"
        or pk.beds.mode not in ("off", "intro_outro")
        or (pk.beds.mode == "intro_outro" and (pk.beds.intro_path or pk.beds.outro_path))
    ):
        parts.append("pkg")
    if rhythm == RHYTHM_CUSTOM:
        # Mukautetussa rytmissä nimi ei kerro mitään ilman lukua.
        parts.append(_seconds(g.min_shot))
    if g.overlap_rule != OVERLAP_WIDE:
        parts.append(g.overlap_rule)
    if g.long_take_rule != LONGTAKE_RETURN:
        parts.append(g.long_take_rule)
    # Mikroliike on tyylivalinta joka vaihtaa koko leikkauksen luonteen:
    # samasta jaksosta syntyy nyt kaksi tiedostoa, eikä Final Cutin
    # selaimessa saa jäädä epäselväksi kumpi niistä liikkuu.
    if g.movement:
        parts.append("shorts" if g.movement_style == "shorts" else "move")
    # Pystyvienti vaihtaa projektin muodon: tuonti on lopputulos eikä
    # välietappi, ja selaimessa saa jäädä epäselväksi kumpi variantti
    # tämä on.
    if g.vertical:
        parts.append("vertical")
        # Asettelu vaihtaa koko kuvan rakenteen (kaksi kuvaa yhtä aikaa),
        # joten sama jakso eri asettelulla on eri tiedosto.
        if g.vertical_layout in LAYOUT_TAGS:
            parts.append(LAYOUT_TAGS[g.vertical_layout])
    if settings.audio.enabled:
        parts.append("audio")
    return " ".join(parts)


def default_output_path(xml_path: str, tag: str = "") -> str:
    """Viennin perusnimi: ``jakso.fcpxml`` -> ``jakso-cut.fcpxml``.

    Erillinen nimi on tahallinen: vienti ei saa osua lähde-XML:n päälle, koska
    silmukassa palataan aina samaan lähteeseen. ``tag`` on ``name_tag``in
    tiiviste ja tulee tunnuksen perään.
    """
    return f"{_output_base(xml_path, tag)}.fcpxml"


def _output_base(xml_path: str, tag: str) -> str:
    """Viennin nimen kanta ilman päätettä ja numeroa."""
    base = f"{derived_base(xml_path)}{OUTPUT_SUFFIX}"
    return f"{base} {tag}" if tag else base


def stamp_now(when: time.struct_time | None = None) -> str:
    """Viennin hetki lyhyesti, «28.8. 9:09».

    Kentät poimitaan eikä nollia riisuta merkkijonosta: ``strftime``in
    tulosta siivoava ``replace(".0", ".")`` osuu myös kellonaikaan, ja
    «10.05» olisi muuttunut «10.5»:ksi kerran kymmenessä minuutissa.
    """
    t = when or time.localtime()
    return f"{t.tm_mday}.{t.tm_mon}. {t.tm_hour}:{t.tm_min:02d}"


def fcp_project_name(name: str, out_path: str, stamp: str = "") -> str:
    """Nimi jonka Final Cut näyttää selaimessaan.

    Tiedostonimi kantaa tagin ja numeron, mutta Final Cut ei näytä
    tiedostonimeä — se näyttää ``<project name>``:n. Ilman erottelua kaikki
    peräkkäiset tuonnit ovat selaimessa saman nimisiä, eikä niistä näe kumpi
    on uudempi tai mistä tiedostosta kumpikin tuli. Se on sama ongelma jonka
    takia viennin tiedostonimi ylipäätään numeroidaan.

    Nimeen liitetään siis se osa tiedoston nimestä joka erottaa sen muista:
    tagi ja numero, esimerkiksi «broadcast audio v8».

    **Lähteen nimi ensin.** «pp 56 baseline.fcpxmld» näkyi Final Cutissa
    nimellä «Rough cut · broadcast · 7.10. 12:23», josta ei näe mistä
    jaksosta leikkaus on (käyttäjä, 2026-10-07).

    **Ja leima**, koska pelkkä tiedostonimi ei riitä. ``next_output_path``
    numeroi vasta silloin kun edellinen vienti on yhä paikallaan, ja tuotu
    vienti siirretään arkistoon tai poistetaan — se on tavallista eikä
    väärin. Seuraava vienti saa silloin saman tiedostonimen, saman tunnuksen
    ja saman nimen, ja Final Cutissa on kaksi samannimistä projektia. Vika on
    hiljainen: tiedosto on kelvollinen, tuonti onnistuu, ja nimi näyttää
    oikealta yksinään katsottuna. Leima ei riipu siitä mitä levylle jäi.
    """
    stem = os.path.splitext(os.path.basename(out_path))[0]
    marker = ""
    source = ""
    at = stem.rfind(OUTPUT_SUFFIX)
    if at >= 0:
        source = stem[:at].strip()
        marker = stem[at + len(OUTPUT_SUFFIX) :].strip()
    parts = [p for p in (source, name, marker, stamp) if p]
    return " · ".join(parts)


def next_output_path(xml_path: str, tag: str = "") -> str:
    """Ensimmäinen vapaa viennin polku.

    ``jakso-cut.fcpxml``, sitten ``jakso-cut v2.fcpxml``, ``v3`` ja niin
    edelleen. Valmiin leikkauksen päälle ei kirjoiteta: edellinen vienti
    on tyypillisesti jo tuotu Final Cutiin ja sitä on ehditty leikata, eikä
    siihen työhön ole enää muuta lähdettä. Numero tulee nimen loppuun
    tunnuksen ja tiivisteen jälkeen, jotta ``pick`` tunnistaa myös numeroidut
    viennit omikseen eikä tarjoa niitä uudeksi lähteeksi.

    Numero juoksee tiivisteen sisällä: eri säätimillä tehty leikkaus on eri
    tiedosto eikä saman tiedoston seuraava versio.
    """
    if _has_upward_component(xml_path):
        raise ValueError(
            f"polku ei saa sisaltaa hakemistoon ylospain suuntaavaa osaa: {xml_path!r}"
        )
    base = _output_base(xml_path, tag)
    if not os.path.exists(f"{base}.fcpxml"):
        return f"{base}.fcpxml"
    number = 2
    while os.path.exists(f"{base} v{number}.fcpxml"):
        number += 1
    return f"{base} v{number}.fcpxml"


def _range_value(value) -> str | None:
    """Tarkistaa asetustiedoston kehysrajan; virheellinen vanha arvo ohitetaan."""
    if value in (None, ""):
        return None
    try:
        return encode_time(str(value))
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _package_settings() -> "PackageSettings":
    return PackageSettings()


@dataclass
class ProjectSettings:
    """Yhden lähde-XML:n asetukset: raitakohtaiset roolit ja globaalit säätimet."""

    tracks: dict[str, TrackConfig] = field(default_factory=dict)
    globals: Globals = field(default_factory=Globals)
    audio: AudioSettings = field(default_factory=AudioSettings)
    package: "PackageSettings" = field(default_factory=_package_settings)
    language: str = ""  # "" = järjestelmän mukaan
    range_start: str | None = None
    range_end: str | None = None
    export_dialect: str = "fcp"  # vientikohde: "fcp" tai "resolve"
    # Päällekuvat (kuvat, videot, alfa-otsikot): jakson oma, ei peritä
    # edelliseltä jaksolta (``_inherit`` kopioi vain raidat ja säätimet).
    inserts: list = field(default_factory=list)
    # Mediatuonnin synkkatulos lähdepoluittain (``media_sync_from_json``).
    # Ei peritä: siirrot kuuluvat juuri näihin tiedostoihin.
    media_sync: dict = field(default_factory=dict)
    # Käyttäjän kulmavalinnat ``(alku, loppu, raita)`` aikajanan sekunteina,
    # järjestyksessä eikä päällekkäin. Ei peritä: hetket ovat tämän jakson.
    angles: list = field(default_factory=list)

    def config_for(self, key: str) -> TrackConfig:
        """Raidan asetukset, oletuksilla luotuna jos raitaa ei ole ennen nähty."""
        cfg = self.tracks.get(key)
        if cfg is None:
            cfg = TrackConfig()
            self.tracks[key] = cfg
        return cfg

    def to_json(self) -> dict:
        out = self._base_json()
        if self.inserts:
            # Avain vain kun inserttejä on: vanhat tiedostot pysyvät samoina.
            out["inserts"] = [i.to_json() for i in self.inserts]
        if self.media_sync:
            out["media_sync"] = self.media_sync
        if self.angles:
            out["angles"] = [list(a) for a in self.angles]
        return out

    def _base_json(self) -> dict:
        return {
            "version": FORMAT_VERSION,
            "globals": self.globals.to_json(),
            "audio": self.audio.to_json(),
            "package": self.package.to_json(),
            "language": self.language,
            "program_range": {"start": self.range_start, "end": self.range_end},
            "export_dialect": self.export_dialect,
            "tracks": {k: v.to_json() for k, v in self.tracks.items()},
        }

    @classmethod
    def from_json(cls, data: dict) -> "ProjectSettings":
        tracks = {
            k: TrackConfig.from_json(v)
            for k, v in (data.get("tracks") or {}).items()
            if isinstance(v, dict)
        }
        # Vanhojen asetusten laaja kattaa koko tallennetun puhujajoukon.
        names = list(dict.fromkeys(
            name for cfg in tracks.values()
            if cfg.role in ("mic", ROLE_CLOSE, ROLE_GROUP, ROLE_SHOT)
            for name in ([cfg.speaker.strip()] if cfg.role in ("mic", ROLE_CLOSE)
                         else cfg.covers)
            if name
        ))
        for cfg in tracks.values():
            if cfg.role == ROLE_CLOSE:
                cfg.covers = [cfg.speaker.strip()] if cfg.speaker.strip() else []
                cfg.role = ROLE_SHOT
                cfg.speaker = ""
            elif cfg.role == ROLE_GROUP:
                cfg.role = ROLE_SHOT
                cfg.speaker = ""
            elif cfg.role == ROLE_WIDE:
                cfg.role, cfg.covers, cfg.context = ROLE_SHOT, list(names), True
                cfg.speaker = ""
        return cls(
            tracks=tracks,
            globals=Globals.from_json(data.get("globals") or {}),
            audio=AudioSettings.from_json(data.get("audio") or {}),
            package=PackageSettings.from_json(data.get("package") or {}),
            language=str(data.get("language") or ""),
            range_start=_range_value((data.get("program_range") or {}).get("start")),
            range_end=_range_value((data.get("program_range") or {}).get("end")),
            export_dialect=(
                data.get("export_dialect")
                if data.get("export_dialect") in ("fcp", "resolve") else "fcp"
            ),
            inserts=inserts_from_json(data.get("inserts")),
            media_sync=media_sync_from_json(data.get("media_sync")),
            angles=angles_from_json(data.get("angles")),
        )


def angles_from_json(data) -> list[tuple[float, float, str]]:
    """Kelvolliset kulmavalinnat. Myöhempi voittaa päällekkäisen osan."""
    out: list[tuple[float, float, str]] = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, (list, tuple)) or len(item) != 3:
            continue
        start, end, key = _finite(item[0]), _finite(item[1]), item[2]
        if start is None or end is None or end <= start or not isinstance(key, str) or not key:
            continue
        kept = []
        for a, b, other in out:
            if a < start:
                kept.append((a, min(b, start), other))
            if b > end:
                kept.append((max(a, end), b, other))
        out = [*kept, (start, end, key)]
    return sorted(out)


def _finite(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def media_sync_from_json(data) -> dict:
    """Tarkistaa tallennetun synkkatuloksen; rikkinäinen osa ohitetaan.

    Muoto: ``{"reference": polku, "tracks": {polku: {"shift_seconds",
    "correlation", "manual", "window_expanded"}}}``. Korrelaatio on ``None``
    kun siirto on annettu käsin tai arviota ei saatu.
    """
    if not isinstance(data, dict) or not isinstance(data.get("reference"), str):
        return {}
    tracks = {}
    for path, item in (data.get("tracks") or {}).items():
        if not isinstance(path, str) or not isinstance(item, dict):
            continue
        shift = _finite(item.get("shift_seconds"))
        if shift is None:
            continue
        tracks[path] = {
            "shift_seconds": shift,
            "correlation": _finite(item.get("correlation")),
            "manual": bool(item.get("manual")),
            "window_expanded": bool(item.get("window_expanded")),
        }
    return {"reference": data["reference"], "tracks": tracks}


def find_previous(xml_path: str) -> str | None:
    """Lähin aiempi asetustiedosto, tai ``None``.

    Sarjassa jokainen jakso on oma vientinsä mutta sama kokoonpano: samat
    kamerat, samat mikit, samat puhujat. Raita-avaimet johdetaan
    tiedostonimistä, joten ne täsmäävät jaksosta toiseen — silloin edellisen
    jakson roolit ovat oikea oletus, ja tyhjä lomake on väärä.

    Etsintä ei mene syvälle: XML:n oma hakemisto, sen yläpuoli ja yläpuolen
    ``.fcpxmld``-paketit. Kauempaa löytyvä tiedosto olisi arvaus.
    """
    if _has_upward_component(xml_path):
        raise ValueError(
            f"polku ei saa sisaltaa hakemistoon ylospain suuntaavaa osaa: {xml_path!r}"
        )
    own = settings_path(xml_path)
    here = os.path.dirname(own)
    above = os.path.dirname(here)
    patterns = [
        os.path.join(here, f"*{SETTINGS_SUFFIX}"),
        os.path.join(above, f"*{SETTINGS_SUFFIX}"),
        # Vanhemmat asetukset ovat pakettien sisällä.
        os.path.join(here, f"*{BUNDLE_EXT}", f"*{SETTINGS_SUFFIX}"),
        os.path.join(above, f"*{BUNDLE_EXT}", f"*{SETTINGS_SUFFIX}"),
    ]
    found: set[str] = set()
    for pattern in patterns:
        found.update(glob.glob(pattern))
    found.discard(own)
    if not found:
        return None
    return max(found, key=os.path.getmtime)


def load(xml_path: str) -> ProjectSettings:
    """Lukee asetukset XML:n vierestä.

    Puuttuva tai rikkinäinen tiedosto ei ole virhe vaan tuottaa oletukset:
    asetukset ovat mukavuus, eivät ehto työskentelylle.
    """
    return (
        read(settings_path(xml_path))
        or read(legacy_settings_path(xml_path))
        or ProjectSettings()
    )


def read(path: str) -> ProjectSettings | None:
    """Lukee yhden asetustiedoston. ``None`` jos sitä ei ole tai se on rikki."""
    if _has_upward_component(path):
        raise ValueError(
            f"polku ei saa sisaltaa hakemistoon ylospain suuntaavaa osaa: {path!r}"
        )
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return ProjectSettings.from_json(json.load(fh))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        # Rikkinäinen asetustiedosto ei saa estää työskentelyä.
        return None


def save(xml_path: str, settings: ProjectSettings) -> str:
    """Kirjoittaa asetukset XML:n viereen.

    Kirjoitus tehdään väliaikaistiedoston kautta, koska tämä ajetaan jokaisen
    liukusäätimen liikkeen jälkeen eikä keskeytys saa jättää puolikasta JSONia.
    """
    path = settings_path(xml_path)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(settings.to_json(), fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return path
