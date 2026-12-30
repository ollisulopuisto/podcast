"""Paikallinen web-käyttöliittymä.

Analyysi jää palvelimen puolelle, koska se on jo Pythonia ja päätöskerros on
numpya. Selain hoitaa vain säätimet ja piirron. Verhokäyrät lasketaan
taustasäikeessä, jotta roolit voi nimetä heti eikä käyttöliittymä jää odottamaan
ffmpegiä.
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import uuid
from dataclasses import dataclass, field
from dataclasses import replace as dataclasses_replace
from fractions import Fraction

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from speechmix import chain, earshot, editor, localweb
from speechmix.binaries import get_binary_path
from speechmix.chain import ChainError
from speechmix.rms import envelope_for

from .. import (
    i18n,
    media_import,
    pick,
    probe,
    program_range,
    project,
    reactions,
    reframe,
    staging,
    thumbs,
)
from .. import insert_plan as insert_plan_mod
from .. import overlays as overlays_mod
from ..activity import app_activity
from ..analysis import (
    CAMERA_MICS,
    Analysis,
    AnalysisError,
    analyze,
    build_grid,
    coverage_notices,
    resolve_roles,
    singleton_shots,
)
from ..audio import cache_dir, mix, silence
from ..decide import WIDE_LABEL, decide
from ..finalcut.read import ReadError, Timeline, read_fcpxml
from ..finalcut.write import (
    WriteError,
    build_fcpxml,
    build_multicam_fcpxml,
    write_fcpxml,
)
from ..i18n import LANGUAGES, t
from ..i18n import t as tr
from ..model import (
    DEFAULT_PROJECT_NAME,
    HOP,
    LAYOUT_PAIR,
    LAYOUTS,
    LONGTAKE_RULES,
    LOUDNESS_TARGETS,
    OVERLAP_RULES,
    RHYTHM_PRESETS,
    ROLE_CLOSE,
    ROLE_GROUP,
    ROLE_MIC,
    ROLE_SHOT,
    ROLE_UNUSED,
    ROLE_WIDE,
    ROLES,
    AudioSettings,
    Globals,
    program_size,
)
from ..overlays import Insert, Refused
from ..paths import get_resource_path
from ..preview import build as build_preview
from ..video import speech as visual_speech
from . import player_api, trailer_api

STATIC_DIR = get_resource_path("server/static")


def _plugin_params(raw) -> dict:
    """Liitännäisen säätimet selaimesta: nimi -> arvo.

    Arvot menevät suoraan ulkopuoliselle liitännäiselle, joten tästä päästää
    läpi vain skalaarit ja korkeintaan sen verran nimiä kuin
    käyttöliittymälle ylipäätään näytetään. Nimiä ei tarkisteta täällä:
    liitännäisen lataus kestää sekunteja eikä sitä tehdä säätökierroksella —
    tuntematon nimi ohitetaan vasta ``chain.apply_parameters``issa.
    """
    if not isinstance(raw, dict):
        return {}
    out: dict = {}
    for name, value in list(raw.items())[: chain.MAX_PARAMS]:
        if isinstance(value, bool):
            out[str(name)] = value
        elif isinstance(value, (int, float)):
            out[str(name)] = float(value)
        elif isinstance(value, str):
            out[str(name)] = value[:120]
    return out


def _written_path(state: "AppState", given: object) -> str:
    """Polku jonka palvelin itse kirjoitti ja joka on yhä levyllä, tai HTTP-virhe.

    Järjestys on tarkoituksellinen: tyhjä ja NUL-polku ovat «ei tiedostoa»
    (404), olemassa oleva vieras polku on kielletty (403) eikä sen olemassaoloa
    kerrota, ja kirjattu mutta poistettu tiedosto on 404.
    """
    path = str(given or "").strip()
    if not path or "\0" in path:
        raise HTTPException(404, t("export.file_missing"))
    known = state.written_path(path)
    if not known:
        raise HTTPException(403, t("export.not_written"))
    if not os.path.exists(known):
        raise HTTPException(404, t("export.file_missing"))
    return known


# Äänittimen omat sanat, jotka eivät ole kenenkään nimi.
_RECORDER_WORDS = frozenset(
    {"take", "track", "tr", "mic", "audio", "rec", "combo", "ch", "channel", "zoom"})


# Kameran ja tallennusalustan sanat videotiedoston nimessä.
_VIDEO_WORDS = frozenset(
    {"camera", "cam", "video", "img", "mvi", "dsc", "gopro", "clip", "wide", "close",
     "webcam", "recording", "remote", "zencastr", "riverside", "zoom", "final"})


def speaker_from_name(name: str, video: bool = False) -> str:
    """Puhujaehdotus tiedoston nimestä, tai tyhjä jos siinä ei ole nimeä."""
    stem = re.sub(r"\.(wav|aiff?|mp3|m4a|flac|bwf)$", "", name, flags=re.IGNORECASE)
    for word in re.split(r"[\s_\-.]+", stem):
        plain = word.rstrip("0123456789")
        if (word.isalpha() and len(word) > 1 and plain.lower() not in _RECORDER_WORDS
                and not (video and plain.lower() in _VIDEO_WORDS)):
            return word.capitalize()
    return ""


@dataclass
class AppState:
    """Palvelimen tila. Yksi XML kerrallaan.

    ``lock`` suojaa asetukset ja analyysin, koska verhokäyriä lasketaan
    taustasäikeessä samaan aikaan kun käyttöliittymä lähettää säätöjä.
    """

    xml_path: str
    timeline: Timeline | None = None
    analysis: Analysis | None = None
    settings: project.ProjectSettings = field(default_factory=project.ProjectSettings)
    progress: dict = field(
        default_factory=lambda: {"done": 0, "total": 0, "current": "", "ready": False}
    )
    load_error: str = ""
    # Inspect-kutsussa tarkistetut mediatiedostot. Esikatselu rendaa ja
    # tarjoilee tiedoston sisältöä, joten se rajoitetaan näihin polkuihin.
    media_paths: set = field(default_factory=set)
    media_mics: set = field(default_factory=set)
    # Nykyisellä mediavalinnalla rendatut esikatseluavaimet: valinnan
    # vaihtuessa vanhat linkit lakkaavat toimimasta (404), vaikka tiedosto
    # jäisi välimuistiin.
    media_preview_keys: set = field(default_factory=set)
    media_sync: dict = field(default_factory=lambda: {
        "running": False, "fraction": 0.0, "current": "", "ready": False,
        "error": "", "result": None,
    })
    # Käynnissä olevan arvion säie ja sen pyyntö (polut, kamera, ikkuna):
    # "running" ei yksin riitä, koska kuollut säie jättäisi sen ikuisesti
    # päälle ja jokainen uusi arvio saisi 409:n.
    media_sync_thread: object = None
    media_sync_request: object = None
    language: str = field(default_factory=i18n.detect)
    inherited_from: str = ""  # mistä roolit perittiin, "" jos ei mistään
    # Kuvan mittaukset media-avaimittain, ja mitä jäi mittaamatta. Erillään
    # äänestä, koska ne ovat eri kestoisia töitä eikä toisen ajaminen saa
    # odottaa toista.
    # Esikatselun ikkuna ohjelma-ajassa, tai None = koko ohjelma. Vain
    # katselua varten: leikkaaminen tapahtuu Final Cutissa.
    preview_window: tuple | None = None
    # Valitsimella valitut mediatiedostot: tunniste -> polku. Insertti otetaan
    # vastaan tunnisteella, ei asiakkaan lähettämällä polulla.
    picked: dict = field(default_factory=dict)
    # Poistetut insertit projekteittain: polku -> tunniste -> Insert. Kumous tuo ne
    # takaisin tunnisteella, joten asiakas ei lähetä tähänkään polkua. Vain istunnon ajan,
    # kuten historia sivulla.
    removed_inserts: dict = field(default_factory=dict)
    # Earshotin asennus taustalla: kestää minuutteja, joten sivu kysyy missä mennään.
    earshot_job: dict = field(default_factory=lambda: {"running": False, "error": ""})
    earshot_stop: threading.Event = field(default_factory=threading.Event)
    # Mitattujen reaktiohetkien välimuisti, ks. reaction_marks.
    _marks: object = None
    _marks_key: tuple | None = None
    # Mitattujen liikehetkien välimuisti, ks. motion_marks.
    _motion: object = None
    _motion_key: tuple | None = None
    video_tables: dict = field(default_factory=dict)
    # Liiketaulukot (``video/motion.py``) leikkausta liikkeeseen varten.
    motion_tables: dict = field(default_factory=dict)
    # Laajojen ja ryhmäkuvien joukkotaulukot (kaikki kasvot), pystyvientiä
    # varten. Erillään, koska lähikuvan taulukko pitää vain suurimman.
    crowd_tables: dict = field(default_factory=dict)
    video_errors: dict = field(default_factory=dict)
    # Istumajärjestys kevyestä otoksesta. Erillään ``video_tables``ista,
    # koska se on eri kysymys eri hinnalla: yksi merkki puhujaa kohti
    # sekunneissa, ei tuhansia ruutuja minuuteissa.
    seating: dict = field(default_factory=dict)
    seating_running: bool = False
    video_progress: dict = field(
        default_factory=lambda: {"done": 0, "total": 0, "current": "",
                                 "fraction": 0.0, "running": False}
    )
    mix_result: mix.MixResult = field(default_factory=mix.MixResult)
    # Renderöinti (``render.py``): vienti videoksi ilman Final Cutia.
    render_progress: dict = field(
        default_factory=lambda: {"running": False, "fraction": 0.0, "path": "",
                                 "error": "", "stopped": False, "encoder": ""})
    # Pysäytyspyynnöt: renderöinnille tapahtuma, äänenkäsittelylle lapsi-
    # prosessi joka lopetetaan.
    render_stop: threading.Event = field(default_factory=threading.Event)
    _mix_child: object = None
    mix_progress: dict = field(
        default_factory=lambda: {
            "done": 0,
            "total": 0,
            "current": "",
            "stage": "",
            "fraction": 0.0,
            "eta": 0,
            "running": False,
        }
    )
    audio_preview: dict = field(default_factory=dict)
    audio_preview_running: bool = False
    # Puhe kuvasta, kun puhujalla on lähikuva mutta ei mikkiä (``video/speech.py``).
    speech_running: bool = False
    speech_fraction: float = 0.0
    speech_errors: dict = field(default_factory=dict)
    lock: threading.RLock = field(default_factory=threading.RLock)
    # Tiedostot jotka palvelin itse kirjoitti (vienti ja sen MP4). Vain niitä
    # voi näyttää Finderissa tai avata Final Cutissa: käyttöliittymä tarjoaa
    # nappia vain viennin polulle, ja muu polku on vieras pyyntö.
    written: set = field(default_factory=set)

    def remember(self, path: str) -> None:
        """Kirjaa palvelimen kirjoittaman tiedoston sellaisenaan, kuten se käyttäjälle annettiin."""
        if path and "\0" not in path:
            with self.lock:
                self.written.add(path)

    def written_path(self, path: str) -> str:
        """Kirjattu polku joka on täsmälleen ``path``, tai ``""``.

        Palauttaa palvelimen oman merkkijonon, ei pyynnön: pyynnön arvoa ei
        käytetä polkuna missään. Käyttöliittymä palauttaa sen merkkijonon jonka
        sai, joten normalisointi (symbolisten linkkien purku) ei ole tarpeen,
        eikä se saa koskea tiedostojärjestelmään pyynnön arvolla.
        """
        with self.lock:
            for known in self.written:
                if known == path:
                    return known
        return ""

    # ---------------------------------------------------------- lataus

    def load(self) -> None:
        """Lukee XML:n ja käynnistää verhokäyrien laskennan taustalle.

        Lukuvirhe ei kaada palvelinta vaan jää ``load_error``iin, jotta
        käyttöliittymä voi näyttää sen ja käyttäjä voi korjata viennin.
        """
        self.load_error = ""
        self.inherited_from = ""
        self.mix_result = mix.MixResult()
        self.audio_preview = {}
        self.audio_preview_running = False
        self.video_tables = {}
        self.crowd_tables = {}
        self.motion_tables = {}
        self.video_errors = {}
        self._marks_key = None
        self._motion_key = None
        self.video_progress.update({"done": 0, "total": 0, "current": "",
                                    "fraction": 0.0, "running": False})
        self.progress = {"done": 0, "total": 0, "current": "", "ready": False}
        try:
            timeline = read_fcpxml(self.xml_path)
        except (ReadError, OSError) as exc:
            self.load_error = str(exc)
            self.progress["ready"] = True
            return
        with self.lock:
            self.timeline = timeline
            self.analysis = Analysis(timeline=timeline)
            self.settings = project.load(self.xml_path)
            self._seed_defaults()
            # Kieli vasta perinnän jälkeen: uudella jaksolla ei ole omia
            # asetuksia, ja kieli tulee edellisestä kuten muutkin.
            if self.settings.language:
                self.language = i18n.normalise(self.settings.language)
            self.adopt_mix()
        threading.Thread(target=self._analyze, daemon=True).start()

    def _inherit(self) -> set[str]:
        """Roolit edellisestä jaksosta. Palauttaa täsmänneet raita-avaimet.

        Kamera ei kerro itsestään kumpaa puhujaa se kuvaa, eikä sitä voi
        päätellä XML:stä — mutta edellinen jakso samasta sarjasta kertoo, ja
        raita-avaimet on johdettu tiedostonimistä juuri siksi että ne kestävät
        jaksosta toiseen. Tyhjä lomake on huonompi oletus kuin viime kerran
        kokoonpano.
        """
        assert self.timeline is not None
        source = project.find_previous(self.xml_path)
        previous = project.read(source) if source else None
        if previous is None:
            return set()
        matched = {t.key for t in self.timeline.tracks if t.key in previous.tracks}
        if not matched:
            return set()
        for key in matched:
            self.settings.tracks[key] = previous.tracks[key]
        # Säätimet ovat leikkaajan makua, eivät jakson ominaisuus. Tämä
        # koskee myös ääntä: kanavanauha, liitännäinen ja vaimennus ovat
        # samat viikosta toiseen samalla kokoonpanolla.
        self.settings.globals = previous.globals
        self.settings.audio = previous.audio
        self.settings.language = previous.language
        self.inherited_from = source or ""
        return matched

    def _seed_defaults(self) -> None:
        """Ensimmäisellä avauksella täytetään roolit niin pitkälle kuin voi.

        Järjestys on paras ensin: edellisen jakson roolit, sitten nimistä
        arvaaminen. Puhujaehdotus tulee mikkitiedoston ensimmäisestä sanasta,
        koska äänitteet nimetään käytännössä aina puhujan mukaan. Kameroita ei
        arvata: monikamerassa kulmat ovat ``1``, ``2``, ``3``.

        Arvaus koskee jokaista raitaa jota asetuksissa ei vielä ole, ei vain
        ensimmäistä avausta: kun raita-avaimet muuttuvat (lukija oppi
        tahdistetut kulmat), tallennetut asetukset ovat vanhoilla avaimilla ja
        uudet raidat jäivät käyttämättömiksi ilman arvausta.
        """
        assert self.timeline is not None
        known = set(self.settings.tracks)
        inherited = set() if known else self._inherit()
        for track in self.timeline.tracks:
            cfg = self.settings.config_for(track.key)
            if track.key in known or track.key in inherited:
                continue
            lowered = track.name.lower()
            if track.has_audio and not track.has_video:
                cfg.role = ROLE_MIC
                cfg.speaker = speaker_from_name(track.name)
            elif track.has_video and any(
                w in lowered for w in ("wide", "laaja", "master")
            ):
                cfg.role = "wide"

    @app_activity("Analyze project audio")
    def _analyze(self) -> None:
        """Taustasäie: purkaa äänet ja laskee verhokäyrät. Kerran per lataus."""
        assert self.timeline is not None
        targets = [m for m in self.timeline.media if m.has_audio]
        self.progress.update({"total": len(targets), "done": 0, "ready": False})

        def report(done: int, total: int, current: str) -> None:
            self.progress.update({"done": done, "total": total, "current": current})

        try:
            result = analyze(self.timeline, progress=report)
            with self.lock:
                self.analysis = result
        except Exception as exc:  # taustasäie ei saa kaatua hiljaa
            self.load_error = t("audio.envelope_failed", error=exc)
            traceback.print_exc()
        finally:
            self.progress["ready"] = True
        # Istumajärjestys heti perään, jos panorointi on päällä. Kytkin
        # käynnistää otoksen vain päälle vaihtaessa, joten ilman tätä
        # asetuksista peritty «panorointi päällä» ei mittaisi koskaan
        # mitään ja vienti kirjoittaisi nolla panorointia hiljaa. Vaatii
        # ruudukon, siksi vasta analyysin jälkeen. Sama koskee reaktioita
        # ja pystyvientiä: kummankin peritty «päällä» vaatisi muuten
        # käsin painetun mittausnapin ennen kuin vienti oikeasti käyttää
        # sitä, ks. ``_wants_video_measurement``.
        if self.settings.globals.panning and not self.seating:
            self.start_seating()
        elif self.video_missing():
            self.start_measure_video()
        if self.settings.audio.enabled:
            self.start_audio_preview()
        self.start_measure_speech()

    def _roles(self):
        """Roolit, ja puhuuko kuva mikittömän puolesta: asetus ``visual_speech``."""
        return resolve_roles(self.timeline, self.settings.tracks,
                             visual=self.settings.globals.visual_speech,
                             camera_audio=self.settings.audio.camera_audio)

    def speech_status(self) -> dict:
        """Puheen mittaus kuvasta käyttöliittymälle.

        ``candidates`` ovat puhujat joilla on lähikuva mutta ei mikkiä, myös kun
        asetus on pois: rivi pysyy näkyvissä, jotta sen saa takaisin päälle.
        """
        candidates: list[str] = []
        if self.timeline is not None:
            candidates = resolve_roles(
                self.timeline, self.settings.tracks, visual=True,
                camera_audio=self.settings.audio.camera_audio).visual_speakers
        return {
            "candidates": candidates,
            "missing": self.speech_missing(),
            "running": self.speech_running,
            "fraction": self.speech_fraction,
            "errors": dict(self.speech_errors),
        }

    def speech_missing(self) -> list[str]:
        """Puhujat joiden puhe pitää lukea kuvasta eikä sitä ole vielä mitattu."""
        if self.timeline is None or self.analysis is None:
            return []
        roles = self._roles()
        missing = []
        for name in roles.visual_speakers:
            keys = [key for speaker, key in singleton_shots(roles)
                    if speaker == name]
            items = [item for key in keys for item in self.timeline.track_media(key)]
            if any(i.key + visual_speech.SUFFIX not in self.analysis.envelopes
                   for i in items):
                missing.append(name)
        return missing

    def start_measure_speech(self) -> bool:
        """Käynnistää puheen mittauksen kuvasta taustalle, jos se ei ole jo menossa."""
        with self.lock:
            if self.speech_running or self.timeline is None or self.analysis is None:
                return False
            if not self.speech_missing():
                return False
            self.speech_running = True
            self.speech_fraction = 0.0
            self.speech_errors = {}
        threading.Thread(target=self.measure_speech, daemon=True).start()
        return True

    @app_activity("Measure speech")
    def measure_speech(self) -> None:
        """Taustasäie: huulten liike lähikuvista puhujille joilla ei ole mikkiä.

        Tulos on verhokäyrä mikin muodossa (``Analysis.envelopes``), joten
        ``build_grid`` päättää siitä kuten mikistä. Välimuistitettu levylle:
        purku ja tunnistin ovat minuutteja, eikä toinen avaus maksa mitään.
        """
        from ..video import detect

        assert self.timeline is not None and self.analysis is not None
        try:
            roles = self._roles()
            detector = detect.load(self.settings.globals.reaction_detector)
            work = [
                (name, item)
                for name in roles.visual_speakers
                for key in (key for speaker, key in singleton_shots(roles)
                            if speaker == name)
                for item in self.timeline.track_media(key)
                if item.key + visual_speech.SUFFIX not in self.analysis.envelopes
            ]
            for done, (name, item) in enumerate(work):
                ranges = [(float(p.start - item.asset_start), float(p.duration))
                          for p in item.placements]

                def report(fraction: float, done=done) -> None:
                    with self.lock:
                        self.speech_fraction = round((done + fraction) / len(work), 4)

                try:
                    env = visual_speech.envelope(item.path, ranges, detector, progress=report)
                except Exception as exc:  # yksi tiedosto ei kaada muita
                    with self.lock:
                        self.speech_errors[name] = str(exc)
                    continue
                with self.lock:
                    key = item.key + visual_speech.SUFFIX
                    self.analysis.envelopes[key] = env
                    self.analysis._aligned = {
                        k: v for k, v in self.analysis._aligned.items() if k[0] != key
                    }
        except Exception as exc:  # taustasäie ei saa kaatua hiljaa
            with self.lock:
                self.speech_errors["speech"] = str(exc)
            traceback.print_exc()
        finally:
            with self.lock:
                self.speech_running = False
                self.speech_fraction = 1.0

    def start_seating(self) -> None:
        """Kevyt otos taustalle, jos sitä ei ole jo menossa."""
        if self.seating_running or self.timeline is None:
            return
        self.seating_running = True
        threading.Thread(target=self.measure_seating, daemon=True).start()

    @app_activity("Measure seating")
    def measure_seating(self) -> None:
        """Taustasäie: kevyt otos pelkkää istumajärjestystä varten.

        Panorointi tarvitsee yhden merkin puhujaa kohti, ei tuhansia
        ruutuja. Täysi mittaus on minuutteja; tämä on sekunteja, joten
        panoroinnin voi laittaa päälle ilman että se vaatii koko
        reaktiokerroksen hinnan.

        Valmiit taulukot voittavat: jos lähikuvat on jo mitattu, tästä ei
        tule uutta ffmpeg-ajoa lainkaan.
        """
        from ..video import analyse as video_analyse
        from ..video import detect

        if self.timeline is None or self.analysis is None:
            return
        try:
            roles = self._roles()
            grid, _, _ = build_grid(self.analysis, self.settings.tracks, roles)
            detector = detect.load(self.settings.globals.reaction_detector)
            self.seating = video_analyse.seating(
                grid, roles, self.timeline, detector, self.video_tables
            )
        except (AnalysisError, ValueError, KeyError, OSError, Exception) as exc:
            self.video_errors = dict(self.video_errors)
            self.video_errors["seating"] = str(exc)
        finally:
            self.seating_running = False
            if self.video_missing():
                self.start_measure_video()

    def start_audio_preview(self) -> bool:
        """Käynnistää äänen esianalyysin taustalle, jos se ei ole jo menossa."""
        with self.lock:
            if self.audio_preview_running or self.timeline is None or self.analysis is None:
                return False
            if not self.settings.audio.enabled:
                return False
            self.audio_preview_running = True
            self.audio_preview["running"] = True
        threading.Thread(target=self.measure_audio_preview, daemon=True).start()
        return True

    @app_activity("Prepare audio preview")
    def measure_audio_preview(self) -> None:
        """Taustasäie: arvioi debleedin, ohjelmatrimmin ja purkaa tilaäänen."""
        if self.timeline is None or self.analysis is None:
            with self.lock:
                self.audio_preview_running = False
            return
        try:
            roles = self._roles()
            grid = self.analysis.grid if self.analysis else None
            program_start = float(self.timeline.start) if self.timeline else 0.0
            data = mix.preview_audio(
                self.timeline,
                roles,
                self.settings.audio,
                grid=grid,
                program_start=program_start,
            )
            with self.lock:
                self.audio_preview = data
                self.audio_preview["ready"] = True
                self.audio_preview["running"] = False
        except Exception as exc:
            with self.lock:
                self.audio_preview = {
                    "ready": True,
                    "running": False,
                    "error": str(exc),
                    "debleed": [],
                    "program_trim": 0.0,
                }
        finally:
            with self.lock:
                self.audio_preview_running = False

    def _wants_video_measurement(self) -> bool:
        """Onko jokin ominaisuus päällä joka tarvitsee ``video_tables``.

        Reaktiokuvat ja pystyvienti molemmat lukevat samaa taulukkoa, ja
        molemmat jäivät kerran erikseen tarkistamatta perinnän jälkeen —
        katso ``_analyze`` ja ``measure_seating``. Yksi paikka jonka
        molemmat kutsuvat pitää ne samassa tahdissa, sen sijaan että
        kolmas ominaisuus unohtuisi samalla tavalla vielä kerran.
        """
        globals_ = self.settings.globals
        return globals_.reactions or globals_.vertical or globals_.cut_on_movement

    def video_missing(self) -> bool:
        """Tarvitseeko jokin päällä oleva ominaisuus mittauksen jota ei ole.

        Lähikuvat reaktioille ja pystyviennille, ja pystyvienti lisäksi
        laajan ja ryhmäkuvien kaikki kasvot. Pelkkä «lähikuvat on mitattu»
        jätti joukon mittaamatta: automaattinen käynnistys ei käynnistynyt,
        ja laaja jäi rajaamatta hiljaa.
        """
        if not self._wants_video_measurement():
            return False
        if self.settings.globals.cut_on_movement and not self.motion_tables:
            return True
        if not self.video_tables:
            return True
        if not self.settings.globals.vertical or self.crowd_tables:
            return False
        from ..video import analyse as video_analyse

        if self.timeline is None:
            return False
        roles = self._roles()
        return bool(video_analyse.crowd_files(roles, self.timeline))

    def start_measure_video(self) -> bool:
        """Käynnistää lähikuvien mittauksen taustalle, jos se ei ole jo menossa."""
        with self.lock:
            if self.video_progress.get("running"):
                return False
            if self.timeline is None or self.analysis is None:
                return False
            self.video_progress.update({"running": True, "fraction": 0.0, "done": 0, "current": ""})
        threading.Thread(target=self.measure_video, daemon=True).start()
        return True

    @app_activity("Measure video")
    def measure_video(self) -> None:
        """Taustasäie: mittaa lähikuvien avainruudut reaktiokuvia varten.

        Säikeessä eikä lapsiprosessissa, toisin kuin äänenkäsittely: siellä
        pakko oli pedalboardin vaatimus ladata VST3 pääsäikeessä. Vision ei
        vaadi mitään sellaista, ja ffmpeg on jo oma prosessinsa.

        Tulos jää välimuistiin levylle, joten toinen ajo on ilmainen — ja
        siksi tämä saa olla painike eikä latauksen yhteydessä tehtävä työ:
        purku on minuutteja, ja useimmiten käyttäjä ei halua reaktiokuvia.
        """
        from ..video import analyse as video_analyse
        from ..video import motion as video_motion

        assert self.timeline is not None and self.analysis is not None
        try:
            roles = self._roles()
            grid, _, _ = build_grid(self.analysis, self.settings.tracks, roles)
            files = video_analyse.close_up_files(grid, roles, self.timeline)
            crowd_files = (video_analyse.crowd_files(roles, self.timeline)
                           if self.settings.globals.vertical else [])
            motion_files = (self._motion_files(grid)
                            if self.settings.globals.cut_on_movement else [])
            whole = len(files) + len(crowd_files) + len(motion_files)
            with self.lock:
                self.video_progress.update({"total": whole, "done": 0,
                                            "fraction": 0.0, "running": True})
        except (AnalysisError, ValueError) as exc:
            with self.lock:
                self.video_errors = {"grid": str(exc)}
                self.video_progress["running"] = False
            return

        def report(fraction: float) -> None:
            with self.lock:
                self.video_progress.update({
                    "fraction": round(float(fraction), 4),
                    "done": int(fraction * max(1, whole)),
                })

        def part(offset: int, count: int):
            """Lähikuvat ja joukko samaan palkkiin tiedostojen määrän suhteessa."""
            return lambda fraction: report((offset + fraction * count) / max(1, whole))

        try:
            # Liike ensin: se on pelkkä ffmpeg-ajo ja valmistuu minuuteissa
            # kasvopurkuun verrattuna, joten pelkkää leikkausta liikkeeseen
            # tarvitseva ei jää odottamaan Visionia.
            motion_tables: dict = {}
            if motion_files:
                motion_tables, motion_errors = video_motion.tables(
                    motion_files,
                    progress=part(0, len(motion_files)))
                errors0 = dict(motion_errors)
            else:
                errors0 = {}
            tables, errors = video_analyse.tables(
                grid, roles, self.timeline, self.settings.globals,
                progress=part(len(motion_files), len(files)))
            errors = {**errors0, **errors}
            crowd: dict = {}
            if crowd_files:
                crowd, crowd_errors = video_analyse.crowd_tables(
                    roles, self.timeline, self.settings.globals,
                    progress=part(len(motion_files) + len(files), len(crowd_files)))
                errors = {**errors, **crowd_errors}
            with self.lock:
                self.video_tables = tables
                self.crowd_tables = crowd
                self.motion_tables = motion_tables
                self.video_errors = errors
                self._marks_key = None
                self._motion_key = None
        except Exception as exc:  # taustasäie ei saa kaatua hiljaa
            with self.lock:
                self.video_errors = {"video": str(exc)}
            traceback.print_exc()
        finally:
            with self.lock:
                self.video_progress.update({"running": False, "fraction": 1.0,
                                            "done": whole})

    def crowd_seats(self, grid, roles) -> tuple[dict, dict[str, list[int]]]:
        """Laajojen ja ryhmäkuvien istujat tiedostoittain.

        Palauttaa ``(median avain -> seats.FileSeats, raidan avain -> puhujat
        joita kuvassa voi olla)``. Laaja voi näyttää kenet tahansa,
        ryhmäkuva vain omansa. Käsin annettu järjestys (``TrackConfig.seats``)
        ohittaa mittauksen niissä tiedostoissa joihin se sopii.
        """
        from .. import seats as seats_mod

        names = [lane.name for lane in grid.speakers]
        index = {name: i for i, name in enumerate(names)}
        covered: dict[str, list[int]] = {}
        if getattr(roles, "shots", None) is not None:
            for shot in roles.shots:
                if shot.context or len(shot.covers) > 1 or shot.key == roles.wide_key:
                    covered[shot.key] = [index[n] for n in shot.covers if n in index]
        else:
            if roles.wide_key:
                covered[roles.wide_key] = list(range(len(names)))
            for key, people in roles.groups.items():
                covered[key] = [index[n] for n in people if n in index]
        found: dict = {}
        if not self.crowd_tables or self.timeline is None:
            return found, covered
        for key, speakers in covered.items():
            cfg = self.settings.tracks.get(key)
            # Kasvo kohdalta vasemmalta oikealle: nimi, tai «ei ihminen»
            # (``seats_mod.NOT_A_PERSON``) tai tuntematon nimi -> ei paikka.
            order = [index.get(n) for n in (cfg.seats if cfg else [])] or None
            for item in self.timeline.track_media(key):
                result = seats_mod.seat_file(
                    self.crowd_tables.get(item.key), item, grid, speakers, order=order)
                if result is not None:
                    found[item.key] = result
        return found, covered

    def seats_view(self, grid, roles) -> dict:
        """Istujat käyttöliittymälle: raidan avain -> osittain vasemmalta oikealle."""
        if not self.settings.globals.vertical or not self.crowd_tables:
            return {}
        found, covered = self.crowd_seats(grid, roles)
        names = [lane.name for lane in grid.speakers]
        out: dict = {}
        for key in covered:
            rows = []
            for item in self.timeline.track_media(key):
                seated = found.get(item.key)
                if seated is None:
                    continue
                rows.append({"part": item.name,
                             "media": item.key,
                             "at": round(float(seated.frame_at), 3),
                             "order": [names[i] for i in seated.left_to_right()],
                             "faces": [{"x": round(b.x, 4), "y": round(b.y, 4),
                                        "w": round(b.w, 4), "h": round(b.h, 4),
                                        "name": names[b.speaker] if b.speaker is not None else ""}
                                       for b in seated.boxes],
                             "margin": round(float(seated.margin), 4),
                             "manual": seated.manual})
            if rows:
                out[key] = rows
        return out

    def reaction_marks(self, grid, roles, program_start):
        """Mitatut reaktiohetket taulukkona, välimuistitettuna.

        Laskenta maksaa mitattuna 24 ms, ja tämä ajetaan joka
        säätökierroksella. Käyttöliittymän vasteaika on tämän projektin
        tärkein vaatimus, joten tulos säilytetään ja lasketaan uudestaan
        vain kun jokin siihen vaikuttava muuttuu — mittaukset tai ne
        asetukset joista pisteytys riippuu.
        """
        globals_ = self.settings.globals
        if not globals_.reactions or not self.video_tables:
            return None
        key = (id(self.video_tables), len(self.video_tables), float(program_start),
               globals_.reaction_turn_max, globals_.reaction_threshold,
               globals_.reaction_length, globals_.reaction_lead,
               globals_.reaction_turn,
               globals_.reaction_gaze, globals_.reaction_smile,
               globals_.reaction_eyes, globals_.reaction_motion,
               globals_.reaction_size)
        if self._marks_key == key:
            return self._marks
        self._marks = reactions.marks(grid, roles, self.timeline,
                                      self.video_tables, globals_,
                                      float(program_start))
        self._marks_key = key
        return self._marks

    def _motion_angle_items(self, grid) -> dict:
        """Kulma (raidan avain) -> sen media-alkiot liikemittausta varten."""
        keys = {lane.close_key for lane in grid.speakers if lane.close_key}
        if grid.wide_key:
            keys.add(grid.wide_key)
        keys.update(shot.key for shot in getattr(grid, "groups", ()) or ())
        # Kaikki valittavat kuvat, ei vain puhujien ensisijaiset lähikuvat:
        # päätös saa valita myös toisen lähikuvan samalle puhujalle, ja
        # senkin liike pitää olla mitattuna tai sen leikkaukset jäävät
        # napsauttamatta.
        keys.update(shot.key for shot in getattr(grid, "shots", ()) or ())
        return {key: list(self.timeline.track_media(key)) for key in sorted(keys)}

    def _motion_files(self, grid) -> list:
        """(media-avain, polku) kaikista kulmina käytetyistä videotiedostoista."""
        seen: dict = {}
        for items in self._motion_angle_items(grid).values():
            for item in items:
                if item.path and item.has_video and item.key not in seen:
                    seen[item.key] = item.path
        return list(seen.items())

    def motion_marks(self, grid, program_start):
        """Mitatut liikehetket taulukkona, välimuistitettuna kuten reaktiot."""
        from ..video import motion as video_motion

        globals_ = self.settings.globals
        if not globals_.cut_on_movement or not self.motion_tables:
            return None
        key = (id(self.motion_tables), len(self.motion_tables),
               float(program_start))
        if self._motion_key == key:
            return self._motion
        self._motion = video_motion.marks(
            self._motion_angle_items(grid), self.motion_tables, grid,
            float(program_start))
        self._motion_key = key
        return self._motion

    def beat_grid(self):
        """Tahdinapaisun ruudukko asetuksista, tai None kun napaisua ei tehdä.

        Napaisu on leikkauksen sääntö ja tahti on musiikin ominaisuus, joten
        kytkin on ``globals``issa ja ruudukko ``beds``issä. Kumpikin on
        oletuksena pois, ja silloin päätös on täsmälleen entisensä.
        """
        if not self.settings.globals.beat_snap:
            return None
        return self.settings.beds.beat_grid()

    def reaction_lane(self, grid, roles, program_start, decision=None) -> list:
        """``(alku, loppu, puhujan indeksi)`` esikatselupalkkia varten.

        Piirretään myös kun asetus on pois: silloin palkki näyttää mitä
        päälle laittaminen toisi, mikä on ainoa tapa arvioida sitä ennen
        vientiä.
        """
        if not self.video_tables:
            return []
        names = [lane.name for lane in grid.speakers]
        wanted = dataclasses_replace(self.settings.globals, reactions=True)
        try:
            found = reactions.find(grid, roles, self.timeline, self.video_tables,
                                   wanted, float(program_start),
                                   decision=decision
                                   or decide(grid, self.settings.globals,
                                             angles=self.settings.angles))
        except (ValueError, KeyError):
            return []
        # -2 = laaja, kuten päätösrivillä: reaktiokuva ei aina näytä sitä
        # kasvoa joka mitattiin, ks. ``reactions._vary``.
        return [(r.start, r.end,
                 -2 if r.shot and r.shot == grid.wide_key
                 else names.index(r.speaker))
                for r in found if r.speaker in names]

    def render_job(self, shots, mic_tracks, replacements, room, ducks,
                   program_start, program_end, movie: str,
                   passthrough: list[str] | None = None,
                   package: tuple[list, list] | None = None,
                   overlays: list | None = None) -> dict:
        """Renderöinnin syöte samoista päätöksistä joilla XML juuri kirjoitettiin.

        Kuvat tulevat kirjoittajalta (``shots``), ääni samoista käsitellyistä
        tiedostoista, vaimennus- ja panorointikäyristä ja tilaäänestä kuin
        viennissä — mitään ei päätetä uudestaan.
        """
        from .. import render

        assert self.timeline is not None
        by_key = self.timeline.media_by_key()
        pans = self.pans_now()
        gain = (self.settings.globals.master_db
                if self.settings.globals.compound_audio else 0.0)

        def placements(item):
            return [(float(p.offset), float(p.end),
                     float(p.source_at(p.offset) - item.asset_start))
                    for p in item.placements]

        sources = []
        for key, speaker in mic_tracks:
            for item in self.timeline.track_media(key):
                sources.append(render.AudioSource(
                    replacements.get(item.key, item.path), placements(item),
                    duck=(ducks or {}).get(speaker) or [],
                    pan=float(pans.get(speaker, 0.0)), gain_db=gain))
        for key, path in room:
            item = by_key.get(key)
            if item is not None:
                sources.append(render.AudioSource(path, placements(item), gain_db=gain))
        # Läpivientiraidat soivat sellaisenaan kuten viennissä (``srcEnable="audio"``);
        # ilman näitä MP4 on mykkä kun mikkirooleja ei ole.
        for key in passthrough or []:
            for item in self.timeline.track_media(key):
                sources.append(render.AudioSource(item.path, placements(item), gain_db=gain))
        # Paketin pohjat soivat omina stereokanavinaan samalla käyrällä kuin
        # vientiin kirjoitetaan — Render ei päätä tasoja itse.
        for clip in (package or ([], []))[1]:
            sources.append(render.AudioSource(
                clip.path,
                [(float(clip.start), float(clip.end), 0.0)],
                duck=list(clip.curve),
                gain_db=clip.base_gain_db,
                stereo=True,
            ))
        if self.settings.globals.vertical:
            from .. import reframe

            width, height = reframe.PROJECT_W, reframe.PROJECT_H
        else:
            width, height = program_size(self.timeline.media)
        frame = self.timeline.frame_duration
        return {"shots": shots, "sources": sources, "width": width, "height": height,
                "frame_duration": frame, "program_start": float(program_start),
                "frames": int(round((program_end - program_start) / frame)),
                "path": movie, "overlays": list(overlays or [])}

    @app_activity("Render video")
    def run_render(self, job: dict) -> None:
        """Taustasäie: renderöi MP4:n. Minuutteja; tila näkyy ``render_progress``issa."""
        from .. import render

        self.render_stop.clear()
        self.render_progress.update({"running": True, "fraction": 0.0,
                                     "path": job["path"], "error": "",
                                     "stopped": False,
                                     "encoder": render.video_backend()[0]})

        def report(fraction: float) -> None:
            self.render_progress["fraction"] = round(float(fraction), 4)

        try:
            render.render_program(job["shots"], job["sources"], job["width"],
                                  job["height"], job["frame_duration"], job["frames"],
                                  job["program_start"], job["path"], progress=report,
                                  stop=self.render_stop,
                                  overlays=job.get("overlays") or None)
        except render.Stopped:
            self.render_progress["stopped"] = True
            print(f"[video] pysäytetty {self.render_progress['fraction'] * 100:.0f} %:ssa, "
                  "tiedostoa ei tehty", flush=True)
        except Exception as exc:  # taustasäie ei saa kaatua hiljaa
            self.render_progress["error"] = str(exc)
            traceback.print_exc()
        finally:
            self.render_progress["running"] = False

    def pans_now(self) -> dict:
        """Vientiin menevä panorointi: mitattu paikka, jos kytkin on päällä.

        Määrää ei säädetä. Paikka mitataan ja leveys on vakio, koska
        «kuinka paljon panorointia» on kysymys johon käyttäjällä ei ole
        vastausta — se on juuri se numero jonka tämä työkalu on olemassa
        päättämään. Kytkin on päällä tai pois.
        """
        if not self.settings.globals.panning:
            return {}
        return self.measured_pans()

    def measured_pans(self) -> dict:
        """Istumajärjestys kuvasta, puhuja -> panorointi.

        Erillään ``pans_now``ista, koska käyttöliittymä näyttää tämän myös
        kytkimen ollessa pois: ominaisuutta ei voi arvioida ennen kuin sen
        on vienyt ja kuunnellut, ja väärin päin oleva panorointi kuulostaa
        oikealta kunnes vertaa kuvaan. Sama sääntö kuin reaktiokerroksella.

        Käyttää samoja mittauksia kuin reaktiokerros, joten mitään ei pureta
        uudestaan. Ilman mittauksia tyhjä: paikkaa jota ei tiedetä ei
        arvata, ja keskus on ainoa arvo joka ei ole koskaan väärin.
        """
        if not self.seating:
            return {}
        return staging.pans(dict(self.seating))

    def reactions_now(self, grid, roles, program_start, decision) -> list:
        """Ehdotetut reaktiokuvat nykyisillä asetuksilla ja mittauksilla.

        Nopea: lukee valmiit taulukot eikä avaa tiedostoja. Tyhjä lista jos
        asetus on pois tai mittauksia ei ole — jälkimmäisestä kerrotaan
        viennin varoituksena, ei tässä.

        ``decision`` on se leikkaus joka viedään, ei uusi ``decide``-kutsu:
        vienti leikkaa mitatuilla reaktiohetkillä (``marks``), ja ilman niitä
        laskettu leikkaus katkeaa eri kohdista. Sitä vasten ``fits`` päästi
        pp 56:ssa Wancken reaktion Wancken oman lähikuvan päälle (25:32), ja
        reaktion loppu näkyi kehystyshyppynä samassa kasvossa.
        """
        if not self.settings.globals.reactions or not self.video_tables:
            return []
        return reactions.find(grid, roles, self.timeline, self.video_tables,
                              self.settings.globals, float(program_start),
                              decision=decision)

    # ---------------------------------------------------------- päätös

    def resolve_program_range(self, lower: Fraction, upper: Fraction):
        """Palauttaa projektin in/out-rajat kuvan kehykseen sovitettuina."""
        return program_range.resolve_range(
            self.settings.range_start,
            self.settings.range_end,
            lower,
            upper,
            self.timeline.frame_duration if self.timeline else Fraction(1, 25),
        )

    def apply(self, payload: dict) -> None:
        """Ottaa käyttöliittymän arvot vastaan ja tallentaa ne."""
        # Esikatselun ikkuna ei ole asetus eikä mene tiedostoon: se on
        # katselutila, joka elää vain istunnon ajan.
        if "preview_window" in payload:
            window = payload.get("preview_window")
            try:
                self.preview_window = (
                    (float(window[0]), float(window[1])) if window else None)
            except (TypeError, ValueError, IndexError):
                self.preview_window = None
        if "angles" in payload:
            self.settings.angles = project.angles_from_json(payload.get("angles"))
        if payload.get("dialect") in ("fcp", "resolve"):
            self.settings.export_dialect = payload["dialect"]
        if "program_range" in payload:
            marks = payload.get("program_range") or {}
            try:
                self.settings.range_start = program_range.encode_time(marks.get("start"))
                self.settings.range_end = program_range.encode_time(marks.get("end"))
            except (TypeError, ValueError, ZeroDivisionError):
                pass
        tracks = payload.get("tracks") or {}
        speakers = []

        def add_speaker(name: str) -> None:
            name = name.strip()[:60]
            if name and name not in speakers:
                speakers.append(name)

        for cfg in self.settings.tracks.values():
            if cfg.role == ROLE_MIC:
                add_speaker(cfg.speaker)
        for cfg in self.settings.tracks.values():
            if cfg.role == ROLE_CLOSE and cfg.speaker.strip():
                add_speaker(cfg.speaker)
            elif cfg.role in (ROLE_SHOT, ROLE_GROUP):
                for name in cfg.covers:
                    add_speaker(name)
        for values in tracks.values():
            if not isinstance(values, dict):
                continue
            role = values.get("role")
            if role in (ROLE_MIC, ROLE_CLOSE) and str(values.get("speaker", "")).strip():
                add_speaker(str(values["speaker"]))
            elif role in (ROLE_SHOT, ROLE_GROUP):
                for name in values.get("covers", []):
                    add_speaker(str(name))
        for key, values in tracks.items():
            if not isinstance(values, dict):
                continue
            cfg = self.settings.config_for(key)
            role = values.get("role")
            if role in ROLES:
                cfg.role = role
            legacy_close = role == ROLE_CLOSE
            legacy_group = role == ROLE_GROUP
            legacy_wide = role == ROLE_WIDE
            if role in (ROLE_CLOSE, ROLE_GROUP, ROLE_WIDE):
                cfg.role = ROLE_SHOT
            if "speaker" in values and role not in (ROLE_CLOSE, ROLE_GROUP, ROLE_WIDE,
                                                      ROLE_SHOT):
                cfg.speaker = str(values["speaker"])[:60]
            if legacy_close:
                speaker = str(values.get("speaker", "")).strip()[:60]
                cfg.covers = [speaker] if speaker else []
                cfg.speaker = ""
                cfg.context = False
            elif legacy_wide:
                cfg.covers = list(speakers)
                cfg.speaker = ""
                cfg.context = True
            elif legacy_group or role == ROLE_SHOT:
                cfg.speaker = ""
                if legacy_group:
                    cfg.context = False
            for name in ("covers", "seats"):
                if name == "covers" and legacy_close:
                    continue
                if name == "covers" and legacy_wide:
                    continue
                if isinstance(values.get(name), list):
                    setattr(cfg, name, [str(n)[:60] for n in values[name]
                                        if str(n).strip()])
            if "context" in values and not legacy_wide:
                cfg.context = bool(values["context"])
            if legacy_wide:
                cfg.context = True
            if "sensitivity_db" in values:
                cfg.sensitivity_db = float(values["sensitivity_db"])
            if "gain_db" in values:
                cfg.gain_db = float(values["gain_db"])
        raw = payload.get("globals") or {}
        g = self.settings.globals
        for name in (
            "min_shot",
            "lead",
            "hang",
            "confirm",
            "dominance_db",
            "min_overlap",
            "wide_every",
            "wide_hold",
            # Reaktiokuvien luvut. Nämä puuttuivat listalta, ja seuraus oli
            # juuri tämän projektin tyypillisin vika: säädin näkyi, liikkui
            # ja ei tehnyt mitään. Rasti ei koskaan päässyt palvelimelle,
            # joka tilan päivitys palautti sen pois, ja vienti kirjoitti
            # oikein nolla reaktiokuvaa. Testi alla estää toistumisen.
            "reaction_turn_max",
            "reaction_spacing",
            "reaction_length",
            "reaction_lead",
            "reaction_turn",
            "reaction_gaze",
            "reaction_smile",
            "reaction_eyes",
            "reaction_motion",
            "reaction_size",
        ):
            if name in raw:
                setattr(g, name, max(0.0, float(raw[name])))
        if "master_db" in raw:
            # Yleissäädin saa olla negatiivinen — ja on käytännössä aina,
            # koska se on vaimennus eikä nosto. Yllä oleva silmukka nollaisi
            # sen, kuten se olisi nollannut reaktiokynnyksenkin.
            g.master_db = float(raw["master_db"])
        if "compound_audio" in raw:
            g.compound_audio = bool(raw["compound_audio"])
        if "reaction_threshold" in raw:
            # Kynnys on z-luku ja saa olla negatiivinen: yllä oleva silmukka
            # nollaisi sen.
            g.reaction_threshold = float(raw["reaction_threshold"])
        if "reactions" in raw:
            was = g.reactions
            g.reactions = bool(raw["reactions"])
            # Sama sääntö: kytkin käynnistää mittauksen. Nappi jää, koska
            # ajo on minuutteja ja sen saa haluta uudestaan, mutta
            # ensimmäistä kertaa ei pidä joutua pyytämään erikseen.
            if g.reactions and not was and self.video_missing():
                self.start_measure_video()
        if "panning" in raw:
            was = g.panning
            g.panning = bool(raw["panning"])
            # Kytkin käynnistää otoksen. Ilman tätä panorointi olisi
            # ominaisuus joka vaatii toisen ominaisuuden mittausnapin
            # painamista ensin, eikä mikään kertoisi sitä.
            if g.panning and not was and not self.seating:
                self.start_seating()
        if "movement" in raw:
            g.movement = bool(raw["movement"])
        if raw.get("movement_style") in movement_styles():
            g.movement_style = raw["movement_style"]
        if "vertical" in raw:
            was = g.vertical
            g.vertical = bool(raw["vertical"])
            # Sama sääntö kuin panoroinnissa: kytkin käynnistää oman
            # mittauksensa. Ominaisuus joka vaatii toisen ominaisuuden
            # mittausnapin painamista ensin, on ominaisuus joka näyttää
            # rikkuneelta.
            if g.vertical and not was and self.video_missing():
                self.start_measure_video()
        if "cut_on_movement" in raw:
            was = g.cut_on_movement
            g.cut_on_movement = bool(raw["cut_on_movement"])
            # Sama sääntö kuin muissakaan kytkimissä: päälle laittaminen
            # käynnistää mittauksen, koska ilman sitä asetus vaikuttaisi
            # hiljaa rikkoutuneelta.
            if g.cut_on_movement and not was and self.video_missing():
                self.start_measure_video()
        if "beat_snap" in raw:
            g.beat_snap = bool(raw["beat_snap"])
        if "wide_reactions" in raw:
            g.wide_reactions = bool(raw["wide_reactions"])
        if raw.get("vertical_layout") in LAYOUTS:
            g.vertical_layout = raw["vertical_layout"]
        if raw.get("overlap_rule") in OVERLAP_RULES:
            g.overlap_rule = raw["overlap_rule"]
        if raw.get("long_take_rule") in LONGTAKE_RULES:
            g.long_take_rule = raw["long_take_rule"]
        if raw.get("rhythm") in RHYTHM_PRESETS:
            g.rhythm = raw["rhythm"]
        if "name_tags" in raw:
            g.name_tags = bool(raw["name_tags"])
        if "visual_speech" in raw:
            was = g.visual_speech
            g.visual_speech = bool(raw["visual_speech"])
            # Päälle vaihtaminen käynnistää mittauksen: kytkin joka vaatii
            # lisäpainikkeen on kytkin joka näyttää rikkinäiseltä.
            if g.visual_speech and not was and self.analysis is not None:
                self.start_measure_speech()
        self._apply_package(payload.get("package") or {})
        self._apply_audio(payload.get("audio") or {})
        if (
            ("audio" in payload or "tracks" in payload)
            and self.settings.audio.enabled
            and self.analysis is not None
        ):
            self.start_audio_preview()
        if "project_name" in raw:
            g.project_name = str(raw["project_name"])[:120] or DEFAULT_PROJECT_NAME
        # Roolit voivat tehdä puhujasta mikittömän: mittaus kuvasta alkaa itse,
        # koska ilman sitä päätös ei valmistu.
        if "tracks" in payload and self.analysis is not None:
            self.start_measure_speech()

    def _apply_package(self, raw: dict) -> None:
        """Jakson paketin asetukset. Vain tunnetut kentät, kuten äänessä."""
        pk = self.settings.package
        for card_name in ("intro", "outro"):
            values = raw.get(card_name) or {}
            card = getattr(pk, card_name)
            if values.get("mode") in ("off", "file", "generated"):
                card.mode = values["mode"]
            if "path" in values:
                card.path = str(values["path"])
            if "text" in values:
                card.text = str(values["text"])
            if "duration" in values:
                with contextlib.suppress(TypeError, ValueError):
                    card.duration = max(0.5, float(values["duration"]))
        credits = raw.get("credits") or {}
        if credits.get("mode") in ("off", "file", "generated"):
            pk.credits.mode = credits["mode"]
        if credits.get("placement") in ("start", "end", "both"):
            pk.credits.placement = credits["placement"]
        if "path" in credits:
            pk.credits.path = str(credits["path"])
        if "text" in credits:
            pk.credits.text = str(credits["text"])
        if "duration" in credits:
            with contextlib.suppress(TypeError, ValueError):
                pk.credits.duration = max(0.5, float(credits["duration"]))
        beds = raw.get("beds") or {}
        if beds.get("mode") in ("off", "intro_outro", "throughout"):
            pk.beds.mode = beds["mode"]
        for name in ("intro_path", "outro_path", "throughout_path"):
            if name in beds:
                setattr(pk.beds, name, str(beds[name]))
        if "keep_music_level" in beds:
            pk.beds.keep_music_level = bool(beds["keep_music_level"])
        # Tahti ja ensimmäinen isku ovat pohjan omia lukuja: negatiivinen
        # ei tarkoita mitään, ja kelvoton arvo jättää ruudukon syntymättä
        # (``BedSettings.beat_grid``), jolloin vienti kertoo sen.
        for name in ("bpm", "first_beat"):
            if name in beds:
                with contextlib.suppress(TypeError, ValueError):
                    setattr(pk.beds, name, max(0.0, float(beds[name])))
        stage = raw.get("stage") or {}
        for name in ("path", "vertical_path"):
            if name in stage:
                setattr(pk.stage, name, str(stage[name]))
        if "title_room" in stage:
            pk.stage.title_room = bool(stage["title_room"])

    def _apply_audio(self, raw: dict) -> None:
        """Äänenkäsittelyn asetukset. Ei käynnistä käsittelyä — se on hidas."""
        a = self.settings.audio
        if "enabled" in raw:
            a.enabled = bool(raw["enabled"])
        if "debleed" in raw:
            a.debleed = bool(raw["debleed"])
        if "declick" in raw:
            a.declick = bool(raw["declick"])
        if "duck" in raw:
            a.duck = bool(raw["duck"])
        if "silence_pass" in raw:
            a.silence_pass = bool(raw["silence_pass"])
        if "program_target" in raw:
            a.program_target = bool(raw["program_target"])
        if "plugin_workers" in raw:
            # Rajaus on ``chain.worker_count``issa; tässä riittää ettei
            # kenttään päädy roskaa eikä negatiivista.
            try:
                a.plugin_workers = max(0, int(raw["plugin_workers"]))
            except (TypeError, ValueError):
                a.plugin_workers = 0
        for name in (
            "duck_db",
            "duck_lookahead",
            "duck_hold",
            "duck_min_open",
            "duck_fade",
            "duck_release",
            "duck_min_closed",
            "duck_min_gap",
            "duck_dominance_db",
            "declick_sensitivity",
            "silence_min_gap",
            "silence_db",
            "silence_fade",
        ):
            if name in raw:
                a.__dict__[name] = float(raw[name])
        for name in (
            "high_pass_hz",
            "target_lufs",
            "peak_threshold_db",
            "leveler_threshold_db",
            "gain_db",
            "room_db",
        ):
            if name in raw:
                a.__dict__[name] = float(raw[name])
        if "plugin_path" in raw:
            wanted = str(raw["plugin_path"]).strip()
            # Tuntematon polku nollataan heti: käsittely kaatuisi siihen
            # vasta minuuttien päästä.
            if wanted != earshot.SPEC and not os.path.exists(wanted):
                wanted = ""
            # Säätimet kuuluvat siihen liitännäiseen josta ne luettiin.
            # Toisen liitännäisen nimet eivät osu mihinkään, ja jos osuvat,
            # ne osuvat väärään säätimeen.
            if wanted != a.plugin_path:
                a.plugin_params = {}
                # Tila on läpinäkymätön ja liitännäiskohtainen: toisen
                # liitännäisen tavut eivät ole tälle mitään.
                a.plugin_state = ""
            a.plugin_path = wanted
        if "plugin_params" in raw:
            a.plugin_params = _plugin_params(raw["plugin_params"])
        if "room_track" in raw:
            keys = {t.key for t in self.timeline.tracks} if self.timeline else set()
            wanted = str(raw["room_track"])
            a.room_track = wanted if wanted in keys else ""
        if "camera_audio" in raw:
            keys = {t.key for t in self.timeline.tracks} if self.timeline else set()
            wanted = str(raw["camera_audio"])
            a.camera_audio = (wanted if wanted in keys or wanted in ("off", CAMERA_MICS)
                              else "auto")

    def mix_freshness(self) -> dict:
        """Montako mikkitiedostoa vastaa nykyisiä asetuksia.

        Kesken ajon ei lasketa: luvut muuttuisivat kyselyn alla, eikä
        edistymispalkki tarvitse niitä.
        """
        if self.timeline is None or self.mix_progress.get("running"):
            return {"fresh": 0, "expected": 0}
        roles = self._roles()
        fresh, total = mix.freshness(self.timeline, roles, self.settings.audio)
        return {"fresh": fresh, "expected": total}

    def adopt_mix(self) -> None:
        """Ottaa levyllä jo olevan käsitellyn äänen tämän istunnon käyttöön.

        Käsittelyn tulos jää lähteen viereen, mutta ``mix_result`` katoaa
        istunnon mukana. Ilman tätä sama jakso uudestaan avattuna vietäisiin
        raakana, vaikka valmis ``[mix]`` on levyllä ja ajan tasalla.

        Kutsutaan latauksessa ja viennissä, ei säätösilmukassa: kutsu tekee
        ``stat``-kutsun kutakin mikkitiedostoa kohti, ja tiedoston lukeminen
        ei kuulu siihen silmukkaan. Jo tiedettyjä ei ylikirjoiteta — oikea
        ajo tietää enemmän kuin levyn tarkastelu.

        Ei ota ``lock``ia itse: vienti pitää sitä jo, eikä ``threading.Lock``
        ole uudelleensyötettävä. Kutsuja vastaa lukosta.
        """
        if self.timeline is None or self.mix_progress.get("running"):
            return
        roles = self._roles()
        found = mix.adopt(self.timeline, roles, self.settings.audio)
        for key, path in found.replacements.items():
            if key not in self.mix_result.replacements:
                self.mix_result.replacements[key] = path
                self.mix_result.skipped += 1
        have = {k for k, _ in self.mix_result.room}
        for key, path in found.room:
            if key not in have:
                self.mix_result.room.append((key, path))
                self.mix_result.skipped += 1
        have = {k for k, _ in self.mix_result.programme}
        for key, path in found.programme:
            if key not in have:
                self.mix_result.programme.append((key, path))
                self.mix_result.skipped += 1

    def _mix_command(self) -> list[str]:
        if getattr(sys, "frozen", False):
            # Pakattu binääri ei ole Python-tulkki: anna sen käynnistää
            # työntekijä erillisenä sisäisenä komentona.
            return [sys.executable, "--audio-worker"]
        return [sys.executable, "-m", "autoraffkat.audio.worker"]

    def stop_mix(self) -> bool:
        """Lopettaa käsittelyn lapsiprosessin. Palauttaa oliko jotain lopetettavaa."""
        child = self._mix_child
        if child is None:
            return False
        self.mix_progress["stopped"] = True
        child.kill()
        return True

    @app_activity("Process audio")
    def run_mix(self, force: bool = False) -> None:
        """Käsittelee äänet taustalla. Kestää minuutteja, ei kuulu silmukkaan.

        ``force`` käsittelee myös ajan tasalla olevat uudestaan. Käyttäjä on
        varmistanut sen erikseen: painike kertoo kun työ on tehty, eikä
        minuuttien ajoa aloiteta vahingossa.
        """
        assert self.timeline is not None
        self.mix_progress.update(
            {
                "done": 0,
                "total": 0,
                "current": "",
                "stage": "",
                "fraction": 0.0,
                "eta": 0,
                "running": True,
            }
        )

        # Käsittely omassa prosessissaan: liitännäinen on ladattava
        # pääsäikeessä, ja palvelimen pääsäie ajaa tapahtumasilmukkaa. Sama
        # ratkaisu estää liitännäistä kaatamasta palvelinta. Ks. audio/worker.py.
        spec = {
            "xml_path": self.timeline.source_path,
            "settings": self.settings.to_json(),
            "force": bool(force),
        }
        command = self._mix_command()
        self.mix_progress["stopped"] = False
        try:
            child = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
            self._mix_child = child
            assert child.stdin is not None and child.stdout is not None
            json.dump(spec, child.stdin)
            child.stdin.close()

            payload: dict = {}
            for line in child.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    print(line, flush=True)  # lapsen oma loki, jo etuliitteellä
                    continue
                kind = message.pop("kind", "")
                if kind == "progress":
                    self.mix_progress.update(
                        message | {"eta": round(message.get("eta", 0.0))}
                    )
                elif kind in ("done", "failed"):
                    payload = message
            child.wait()

            if self.mix_progress.get("stopped"):
                # Pysäytetty: valmiiksi ehtineet tiedostot käyttöön kuten
                # aina (``adopt``), keskeneräinen ei — sen leima puuttuu.
                self.adopt_mix()
            elif "error" in payload:
                self.mix_result = mix.MixResult(errors={"mix": payload["error"]})
            elif payload:
                result = mix.MixResult(
                    processed=payload.get("processed", 0),
                    skipped=payload.get("skipped", 0),
                    gains=payload.get("gains", {}),
                    errors=payload.get("errors", {}),
                    replacements=payload.get("replacements", {}),
                    room=[tuple(pair) for pair in payload.get("room", [])],
                    program_trim=payload.get("program_trim", 0.0),
                )
                with self.lock:
                    self.mix_result = result
            elif child.returncode != 0:
                self.mix_result = mix.MixResult(
                    errors={"mix": t("audio.worker_died", code=child.returncode)}
                )
        except Exception as exc:  # taustasäie ei saa kaatua hiljaa
            self.mix_result = mix.MixResult(errors={"mix": str(exc)})
            traceback.print_exc()
        finally:
            self._mix_child = None
            self.mix_progress["running"] = False
            self.mix_progress["stage"] = ""

    def insert_plan_now(self, decision, range_start, range_end):
        """Insertit nykyiseen leikkaukseen: ``overlays.Plan``; tyhjä jos insertejä ei ole."""
        from .. import insert_plan

        inserts = list(self.settings.inserts)
        cards = [
            (a, b) for kind, a, b in _package_preview_spans(
                self, range_start, range_end)
            if not kind.startswith("bed_")
        ] if inserts else []
        return insert_plan.build_plan(
            inserts, decision.segments, float(range_start), float(range_end),
            cards, not self.settings.globals.vertical,
        )

    def compute(self) -> dict:
        """Ajaa päätöskerroksen ja kokoaa vastauksen käyttöliittymälle.

        Puutteelliset roolit palautuvat ``ok: False`` ja luettavana listana,
        eivät HTTP-virheenä: ne ovat normaali välitila silmukassa.

        Avain ``_grid`` on sisäinen: vienti tarvitsee saman päätöksen, eikä sitä
        lasketa kahdesti. Se poistetaan ennen JSONiksi kirjoittamista.
        """
        if self.timeline is None or self.analysis is None:
            raise HTTPException(409, self.load_error or t("export.not_loaded"))
        started = time.perf_counter()
        roles = self._roles()
        problems = list(roles.problems)
        # Kuvasta luettava puhe: ilman mittausta kaistaa ei ole, ja päätös
        # olisi leikkaus vain mikillisistä, hiljaa väärä.
        waiting = self.speech_missing()
        if waiting:
            names = ", ".join(waiting)
            if self.speech_errors:
                problems.append(t("speech.failed", names=names,
                                  error="; ".join(self.speech_errors.values())))
            else:
                problems.append(t("speech.measuring", names=names,
                                  percent=int(self.speech_fraction * 100)))
        for track in self.timeline.tracks:
            cfg = self.settings.tracks.get(track.key)
            if not cfg or cfg.role != ROLE_MIC:
                continue
            problems += [
                self.analysis.errors[k]
                for k in track.media_keys
                if k in self.analysis.errors
            ]
        if problems:
            return {"ok": False, "problems": problems, "ms": 0.0,
                    "speech": self.speech_status()}
        try:
            grid, program_start, program_end = build_grid(
                self.analysis, self.settings.tracks, roles
            )
        except AnalysisError as exc:
            return {"ok": False, "problems": [str(exc)], "ms": 0.0,
                    "speech": self.speech_status()}

        # Mitatut reaktiohetket päätökselle: aikakatkaisu tietää vain että
        # aikaa on kulunut, mittaus että jotain tapahtuu. Taulukkona, koska
        # päätöskerros ei lue tiedostoja.
        marks = self.reaction_marks(grid, roles, program_start)
        motion = self.motion_marks(grid, program_start)
        decision = decide(grid, self.settings.globals, marks=marks,
                          motion=motion, angles=self.settings.angles,
                          beat=self.beat_grid())
        lane = self.reaction_lane(grid, roles, program_start, decision)
        names = [speaker.name for speaker in grid.speakers]
        seats_view = self.seats_view(grid, roles)
        counts: dict[str, int] = {}
        for seg in decision.segments:
            counts[seg.label] = counts.get(seg.label, 0) + 1
        elapsed = (time.perf_counter() - started) * 1000.0
        rng = self.resolve_program_range(program_start, program_end)
        insert_rows = insert_plan_mod.rows(
            self.settings.inserts, self.insert_plan_now(decision, *rng))
        return {
            "ok": True,
            "inserts": insert_rows,
            "problems": [],
            "notices": coverage_notices(self.timeline.tracks, self.settings.tracks),
            "program": {
                "start": float(program_start),
                "end": float(program_end),
                "duration": float(program_end - program_start),
                "range_start": float(self.resolve_program_range(program_start, program_end)[0]),
                "range_end": float(self.resolve_program_range(program_start, program_end)[1]),
                "range_marked": bool(self.settings.range_start or self.settings.range_end),
            },
            "segments": [
                {
                    "start": s.start,
                    "end": s.end,
                    "duration": s.duration,
                    "label": s.label,
                    "angle": s.angle,
                    "manual": s.manual,
                    "gallery": list(s.gallery),
                    "rule": s.rule,
                }
                for s in decision.segments
            ],
            "counts": counts,
            # Miksi kukin leikkaus on tässä: montako kuvan kukin sääntö
            # sijoitti, vahvin ensin (``cutrules.counts``).
            "rules": decision.rules,
            # Laajan tunnus on aineistoa, ei käyttöliittymän tekstiä: sama
            # merkkijono päätyy vientiin rooliksi. Käyttöliittymä kääntää sen
            # näytölle, ja tarvitsee siihen tiedon siitä mikä tunnus se on.
            "wide_label": WIDE_LABEL,
            # Reaktiokuvat samaan palkkiin: niiden ajoitus suhteessa puheeseen
            # on koko kysymys, eikä sitä näe erillisestä listasta.
            "preview": build_preview(
                grid, decision, reactions=lane,
                # Korttien sijoittelu ratkaistulle ohjelmarajalle kuten
                # viennissä; palkin näkymä pitää koko ruudukon rajansa.
                package_clips=_package_preview_spans(
                    self, *self.resolve_program_range(program_start, program_end),
                ),
                window=self.preview_window,
                silence_spans=(silence.dead_air_spans(
                    grid, self.settings.audio.silence_min_gap
                ) if self.settings.audio.silence_pass else ()),
                silence_fade=self.settings.audio.silence_fade,
            ),
            # Myös listaan: palkista näkee rytmin, listasta tarkan hetken.
            "reactions": [
                {"speaker": WIDE_LABEL if index < 0 else names[index],
                 "start": float(start), "end": float(end)}
                for start, end, index in lane
            ],
            # Tuoreus mukaan säätökierrokselle, jotta painike vanhenee samalla
            # hetkellä kuin tulos: asetuksen muutos tekee valmiista työstä
            # vanhentunutta, ja se on nähtävä kysymättä erikseen.
            "mix_fresh": self.mix_freshness(),
            # Laajojen ja ryhmäkuvien istujat vasemmalta oikealle, osittain.
            # Näkyviin, koska mitattu järjestys voi olla väärin ja pystyvienti
            # rajaisi silloin väärän ihmisen — ja sen näkee vasta viennistä.
            "seats": seats_view,
            # Lähde-XML:n omat leikkaukset (jatkuvuushypyt), ohjelman sekunteina.
            "edits": [float(e) for e in grid.edits],
            "speech": self.speech_status(),
            "ms": round(elapsed, 1),
            "_grid": (grid, program_start, program_end, decision),
        }


_INSERT_EXTENSIONS = frozenset({
    ".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp", ".gif", ".heic",
    ".mov", ".mp4", ".m4v", ".webm", ".mkv", ".avi", ".mxf",
})


def _insert_media_path(raw: str) -> str:
    """Insertin tiedosto: ratkaistu absoluuttinen polku, tavallinen tiedosto, mediapääte.

    Ei rajaa kansiota: lähde voi olla missä tahansa, mutta polku normalisoidaan
    (``..`` ja symlinkit ratkaistaan) ja vain mediatiedostot päästetään ffprobelle.
    Tyhjä merkkijono = hylätty.
    """
    if not raw or "\x00" in raw:
        return ""
    resolved = os.path.realpath(os.path.expanduser(raw))
    if not os.path.isabs(resolved) or not os.path.isfile(resolved):
        return ""
    if os.path.splitext(resolved)[1].lower() not in _INSERT_EXTENSIONS:
        return ""
    return resolved


def _trial_decode(path: str) -> bool:
    """Yhden ruudun koepurku ffmpegillä: alfa-HEVC ei välttämättä aukea."""
    import subprocess

    from speechmix.binaries import get_binary_path

    try:
        done = subprocess.run(
            [get_binary_path("ffmpeg"), "-v", "error", "-i", path,
             "-frames:v", "1", "-f", "null", "-"],
            capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def _package_preview_spans(state, start, end) -> list[tuple[str, float, float]]:
    """Pakettipalkin spanit: sijoittelu ilman sivuvaikutuksia.

    Kestot tulevat ffprobe-välimuistista kuten viennissä, mutta esikatselu
    ei aja Tekstitystä eikä äänekkyysmittausta — generoiduilla korteilla on
    asetusten kesto, joten ne näkyvät ilman renderöintiäkin.
    """
    from .. import probe
    from ..package import active_bed_paths, audio_clips, video_clips

    pk = state.settings.package
    paths = [
        c.path for c in (pk.intro, pk.outro, pk.credits)
        if c.mode == "file" and c.path
    ] + list(active_bed_paths(pk.beds))
    durations = {}
    for path in paths:
        info = probe.info(path)
        if info.get("duration"):
            durations[path] = float(info["duration"])
    if end <= start:
        return []
    spans = [
        (clip.kind, float(clip.start), float(clip.end))
        for clip in video_clips(pk, start, end, durations)
    ]
    spans += [
        (clip.kind, float(clip.start), float(clip.end))
        for clip in audio_clips(pk, start, end, [], durations)
    ]
    return spans


def _warn_missing_sources(timeline, warnings: list) -> None:
    """Lähdetiedosto poissa (irrotettu levy, siirretty kansio): vienti kelpaa,
    mutta puute näkyisi muuten vasta Final Cutissa tai renderöinnin virheenä."""
    gone = sorted({os.path.basename(m.path) for m in timeline.media
                   if m.path and not os.path.exists(m.path)})
    if gone:
        names = ", ".join(gone[:3]) + (" …" if len(gone) > 3 else "")
        warnings.append(t("export.source_missing", n=len(gone), names=names))


def _gallery_stage(settings, segments, warnings):
    """Gallerian tausta vientiin (``layout.Stage``), tai None ja syy varoituksiin."""
    from .. import stage as stage_mod

    chosen = settings.package.stage
    if not (chosen.path or chosen.vertical_path):
        return None
    if not any(len(s.gallery) >= 2 for s in segments):
        warnings.append(t("export.stage_unused"))
        return None
    path = chosen.vertical_path if settings.globals.vertical else chosen.path
    if not path:
        warnings.append(t("export.stage_shape"))
        return None
    found, problem = stage_mod.load(path, chosen.title_room)
    if found is None:
        name = os.path.basename(path)
        warnings.append({
            "missing": lambda: t("export.stage_missing", name=name),
            "format": lambda: t("export.stage_format", name=name),
            "transparent": lambda: t("export.stage_transparent", name=name),
        }[problem]())
    return found


def _package_work_dir(xml_path: str | None, out_path: str) -> str:
    """Vientikohtainen työhakemisto generoiduille korteille.

    Tulosteen nimi yksinään ei riitä avaimeksi: sama tiedostonimi toiseen
    hakemistoon on eri vienti, ja yhteinen hakemisto korvaisi aiemman
    viennin kortit alta. Siksi perään tiiviste koko polusta.
    """
    import hashlib

    stem = os.path.splitext(os.path.basename(out_path))[0]
    digest = hashlib.sha256(os.path.abspath(out_path).encode()).hexdigest()[:8]
    return os.path.join(os.path.dirname(xml_path or "."),
                        ".autoraffkat-paketti", f"{stem}-{digest}")


def _package_plan(state, grid, program_start, program_end, warnings, work_dir):
    """Paketin klippisuunnitelma vientiin, tai None kun paketti on pois.

    Tiedostojen kestot ja mitat luetaan ffprobesta; äänekkyys vain kun
    tasonsovitus on käytössä (keep-music-level ohittaa). Puuttuva tiedosto
    on varoitus eikä hiljainen puute: «asetus päällä, tuloksessa ei mitään»
    on tämän projektin toistuva vika.
    """
    from .. import probe
    from ..package import active_bed_paths, audio_clips, speech_spans, video_clips

    pk = state.settings.package
    if (
        pk.intro.mode == "off"
        and pk.outro.mode == "off"
        and pk.credits.mode == "off"
        and pk.beds.mode == "off"
    ):
        return None

    if any(c.mode == "generated" for c in (pk.intro, pk.outro, pk.credits)):
        from ..package import generated_source_available, materialize_generated

        if generated_source_available():
            # Kortit renderöidään vientikohtaiseen työhakemistoon (kutsija
            # johtaa sen tulostenimestä): aiempi vienti viittaa omiin
            # tiedostoihinsa, eikä uudelleenvienti korvaa niitä alta.
            pk, problems = materialize_generated(pk, work_dir)
            for problem in problems:
                warnings.append(t("export.package_generated_failed", error=problem))
        else:
            warnings.append(t("export.package_generated_unavailable"))

    # Generoiduksi jäänyt kortti (Tekstitys puuttuu tai renderöinti
    # epäonnistui) ei saa päätyä aikajanalle: sillä ei ole tiedostoa,
    # ja tyhjä polku rikkoisi viennin. Käytetään aina kopiota, jotta
    # tallennetut asetukset eivät muutu.
    from ..package import PackageSettings

    pk = PackageSettings.from_json(pk.to_json())
    for card in (pk.intro, pk.outro, pk.credits):
        if card.mode == "generated":
            card.mode = "off"

    paths = set()
    for card in (pk.intro, pk.outro, pk.credits):
        if card.mode == "file" and card.path:
            paths.add(card.path)
    for path in active_bed_paths(pk.beds):
        paths.add(path)
    infos = {path: probe.info(path) for path in sorted(paths)}
    for path, info in infos.items():
        if not info:
            warnings.append(t("export.package_missing", name=os.path.basename(path)))
    durations = {
        path: float(info["duration"])
        for path, info in infos.items()
        if info.get("duration")
    }

    bed_loudness = {}
    beds = pk.beds
    if beds.mode != "off" and not beds.keep_music_level:
        for path in active_bed_paths(beds):
            if infos.get(path):
                value = probe.loudness(path)
                if value is not None:
                    bed_loudness[path] = value
                else:
                    warnings.append(
                        t("export.package_loudness", name=os.path.basename(path))
                    )
    speech_lufs = (
        state.settings.audio.target_lufs if state.settings.audio.enabled else None
    )
    if active_bed_paths(beds) and not beds.keep_music_level and speech_lufs is None:
        # Tasonsovitusta ei voi tehdä ilman puheen tasoa: älytään olla
        # hiljaa, vaan kerrotaan että pohja soi alkuperäisellä voimakkuudella.
        warnings.append(t("export.package_bed_unmatched"))
    vclips = video_clips(pk, program_start, program_end, durations)
    for clip in vclips:
        info = infos.get(clip.path) or {}
        video = info.get("video") or {}
        if video.get("width"):
            clip.width, clip.height = int(video["width"]), int(video["height"])
        if video.get("fps"):
            clip.fps = float(video["fps"])
    aclips = audio_clips(
        pk,
        program_start,
        program_end,
        speech_spans(grid),
        durations,
        bed_loudness,
        speech_lufs,
    )
    for clip in aclips:
        audio = (infos.get(clip.path) or {}).get("audio") or {}
        if audio.get("channels"):
            clip.channels = int(audio["channels"])
        if audio.get("rate"):
            clip.rate = int(audio["rate"])
    if not vclips and not aclips:
        return None
    return (vclips, aclips)


def _passthrough_tracks(state: AppState, mic_tracks: list) -> list[str]:
    """Raidat joiden ääni soi lähteen tavoin: ei mikkirooleja, vain miksaus.

    Kun yhtään mikkiä ei ole roolitettu (puhe luetaan kuvasta), viennin
    jokainen ``mc-source`` olisi ``video`` ja ääni puuttuisi (pp 57 FCP:ssä).
    Silloin käyttämättömäksi jätetyt pelkkää ääntä sisältävät raidat kytketään
    päälle sellaisenaan. Jos mikkejä on, rooli päättää eikä tätä käytetä.
    """
    if mic_tracks or state.timeline is None:
        return []
    out = []
    for track in state.timeline.tracks:
        cfg = state.settings.tracks.get(track.key)
        if cfg is not None and cfg.role != ROLE_UNUSED:
            continue
        items = state.timeline.track_media(track.key)
        if items and all(i.has_audio and not i.has_video for i in items):
            out.append(track.key)
    return out


def _video_json(state: AppState) -> dict:
    """Kuvan mittausten tila käyttöliittymälle.

    Tiedostojen määrä on huonoin saatavilla oleva luku: neljä lähikuvaa
    tarkoittaa kahta kameraa kahdessa osassa, ei neljää kuvaa. Ruudut ja
    portin läpäisseet hetket kertovat mitä oikeasti on.

    Läpäisseiden määrä lasketaan joka kyselyllä, koska se muuttuu heti kun
    porttia liikuttaa — numpyta valmiiden taulukoiden yli, ei yhtään
    tiedostonlukua, joten se kelpaa säätökierrokselle.
    """
    frames = faces = 0
    for table in state.video_tables.values():
        found = table.get("found")
        if found is None:
            continue
        frames += int(len(found))
        faces += int(found.sum())

    candidates = placed = None
    # Mihin panorointi puhujat asettaa. Näkyviin, koska muuten ominaisuutta
    # ei voi arvioida ennen kuin sen on vienyt ja kuunnellut — ja väärin
    # päin oleva panorointi kuulostaa oikealta kunnes vertaa kuvaan. Sama
    # sääntö kuin reaktiokerroksella: näytetään myös kytkimen ollessa pois.
    pans = state.measured_pans()
    if state.video_tables and state.timeline is not None and state.analysis:
        try:
            roles = state._roles()
            grid, program_start, _ = build_grid(
                state.analysis, state.settings.tracks, roles)
            # Laskenta ei katso ``reactions``-asetusta, samasta syystä kuin
            # mittauskaan: luku kertoo mitä aineistossa on, ja asetus
            # päättää käytetäänkö sitä. Muuten se näyttäisi nollaa
            # silloinkin kun ehdokkaita on satoja.
            wanted = dataclasses_replace(state.settings.globals, reactions=True)
            # Kaksi lukua, koska ne vastaavat eri kysymyksiin: portin läpi
            # kertoo mitä aineistossa on ja liikkuu säätimen mukana,
            # vientiin päätyvät on käytännössä ``reaction_spacing``in
            # määräämä. Pelkkä jälkimmäinen saa säätimen näyttämään
            # rikkinäiseltä — mitattuna se liikkui 121:stä 129:ään samalla
            # kun ehdokkaat menivät 1118:sta 1572:een.
            candidates = len(reactions.candidates(
                grid, roles, state.timeline, state.video_tables,
                wanted, float(program_start)))
            placed = len(reactions.find(
                grid, roles, state.timeline, state.video_tables,
                wanted, float(program_start),
                decision=decide(grid, state.settings.globals,
                                angles=state.settings.angles)))
        except (AnalysisError, ValueError, KeyError):
            candidates = placed = None

    return {
        "progress": dict(state.video_progress),
        "measured": len(state.video_tables),
        "frames": frames,
        "faces": faces,
        "candidates": candidates,
        "placed": placed,
        "pans": pans,
        "seating": bool(state.seating) or state.seating_running,
        "errors": sorted(state.video_errors.values()),
    }


def _audio_warnings(state: AppState, roles, replacements: dict) -> list[str]:
    """Kertoo jos vienti käyttää raakaa ääntä vaikka käsittely on päällä.

    Vienti viittaa vain valmiisiin tiedostoihin, joten kesken käsittelyn
    vietäessä tulos on ehjä mutta käsittelemätön. Se on juuri sellainen ero
    jota ei huomaa Final Cutissa ennen kuin kuuntelee — ja silloin leikkaus on
    jo tehty, eikä uusi vienti tuo tehtyjä muokkauksia mukanaan.
    """
    if state.timeline is None or not state.settings.audio.enabled:
        return []
    expected = {
        item.key
        for keys in roles.mics.values()
        for key in keys
        for item in state.timeline.track_media(key)
        if item.path
    }
    # Muistiinpanot ensin: ne kertovat mitä jäi tekemättä vaikka tiedosto
    # syntyi — ohitettu liitännäinen, tavoitetaso johon ei osuttu. Tiedostot
    # ovat paikallaan, joten alla oleva tarkistus ei huomaisi niistä mitään.
    said: list[str] = []
    for notes in state.mix_result.notes.values():
        for note in notes:
            if note not in said:
                said.append(note)

    missing = expected - set(replacements)
    if not missing:
        return said
    if state.mix_progress.get("running"):
        return [*said,
                t("export.audio_running", missing=len(missing), total=len(expected))]
    return [*said,
            t("export.audio_missing", missing=len(missing), total=len(expected))]


def _remember_media_sync(xml_path: str, shifts: dict, sync) -> None:
    """Tallentaa tuonnin synkkatuloksen uuden lähteen asetuksiin.

    FCPXML säilyttää vain leikkeiden paikat; korrelaatio, vertailukamera ja
    tieto käsin annetusta siirrosta katosivat tuonnissa, eikä tulosta voinut
    tarkistaa jälkikäteen. Tiedosto kirjoitetaan ennen avausta ilman
    raitoja, joten edellisen jakson roolien perintä toimii kuten ennenkin.
    """
    sync = sync if isinstance(sync, dict) else {}
    reference = sync.get("reference")
    if not isinstance(reference, str) or not reference:
        return
    details = sync.get("tracks") if isinstance(sync.get("tracks"), dict) else {}
    tracks = {}
    for media_path, shift in shifts.items():
        detail = details.get(media_path) if isinstance(details.get(media_path), dict) else {}
        tracks[os.path.abspath(os.path.expanduser(media_path))] = {
            "shift_seconds": shift,
            "correlation": detail.get("correlation"),
            "manual": detail.get("manual", True),
            "window_expanded": detail.get("window_expanded", False),
        }
    record = project.media_sync_from_json({
        "reference": os.path.abspath(os.path.expanduser(reference)),
        "tracks": tracks,
    })
    if not record:
        return
    settings = project.read(project.settings_path(xml_path)) or project.ProjectSettings()
    settings.media_sync = record
    project.save(xml_path, settings)


def _track_sync_json(state: AppState, path: str) -> dict | None:
    """Raidan synkkatulos kortille, tai ``None`` jos lähde ei tullut tuonnista."""
    record = state.settings.media_sync if state.settings else {}
    if not record or not path:
        return None
    reference = record["reference"]
    if path == reference:
        return {"reference": True}
    item = record["tracks"].get(path)
    if item is None:
        return None
    return {**item, "reference": False,
            "reference_name": os.path.splitext(os.path.basename(reference))[0]}


def _track_json(state: AppState, track) -> dict:
    """Yksi raita käyttöliittymälle: rooli, säätimet ja osat.

    Monikamerassa raita on sama kulma useassa osassa, joten mitat ja
    varoitukset kootaan osista. Käyttöliittymä näyttää yhden rivin, ei kuutta.
    """
    assert state.timeline is not None
    items = state.timeline.track_media(track.key)
    span = state.timeline.track_span(track.key) or (0, 0)
    first = items[0] if items else None
    errors = (
        [state.analysis.errors.get(m.key, "") for m in items] if state.analysis else []
    )
    facts = probe.info(first.path) if first and first.path else {}
    return {
        "key": track.key,
        "name": track.name,
        "kind": "video" if track.has_video else "audio",
        "probe": facts,
        # Osien yhteiskesto ja -koko: raita on yksi asia, vaikka tiedostoja
        # olisi monta.
        "total_size": sum((probe.info(m.path).get("size") or 0) for m in items),
        "total_duration": sum((probe.info(m.path).get("duration") or 0) for m in items),
        "path": first.path if first else "",
        "sync": _track_sync_json(state, first.path if first else ""),
        "missing": any(m.path and not os.path.exists(m.path) for m in items),
        "has_video": track.has_video,
        "has_audio": track.has_audio,
        "width": first.width if first else 0,
        "height": first.height if first else 0,
        "fps": (
            round(float(1 / first.frame_duration), 3)
            if first and first.frame_duration
            else None
        ),
        "audio_channels": first.audio_channels if first else 0,
        "timeline_start": float(span[0]),
        "timeline_end": float(span[1]),
        "parts": [
            {
                "name": m.name,
                "path": m.path,
                "missing": bool(m.path) and not os.path.exists(m.path),
            }
            for m in items
        ],
        "angle_name": first.angle_name if first else "",
        "thumb": bool(track.has_video and first and first.path),
        "config": state.settings.config_for(track.key).to_json(),
        "envelope_error": next((e for e in errors if e), ""),
    }


def movement_styles() -> tuple[str, ...]:
    from .. import movement as movement_mod

    return movement_mod.STYLES


def _state_json(state: AppState) -> dict:
    """Koko tila käyttöliittymälle: raidat, roolit, säätimet ja edistyminen."""
    from ..package import generated_source_available_cached

    timeline = state.timeline
    tracks = (
        [_track_json(state, t) for t in timeline.tracks] if timeline is not None else []
    )
    return {
        "xml_path": state.xml_path,
        # Ilman avattua lähdettä (sovellus käynnistetty tyhjästä kansiosta)
        # polkuja ei ole; aiemmin tämä kaatoi /api/staten ja koko näkymän.
        "settings_path": (
            project.settings_path(state.xml_path) if state.xml_path else ""
        ),
        "output_path": (
            project.next_output_path(state.xml_path, project.name_tag(state.settings))
            if state.xml_path
            else ""
        ),
        "name": timeline.name if timeline else "",
        "kind": timeline.kind if timeline else "",
        "parts": len(timeline.multicams) if timeline else 0,
        "fps": (round(float(1 / timeline.frame_duration), 3) if timeline else None),
        "tracks": tracks,
        "globals": state.settings.globals.to_json(),
        "progress": state.progress,
        "media_sync": dict(state.media_sync),
        "program_range": {
            "start": float(Fraction(state.settings.range_start)) if state.settings.range_start else None,
            "end": float(Fraction(state.settings.range_end)) if state.settings.range_end else None,
        },
        "inherited_from": state.inherited_from,
        "language": state.language,
        "languages": list(LANGUAGES),
        "audio": state.settings.audio.to_json(),
        "package": state.settings.package.to_json(),
        # Generoidut kortit tarvitsevat Tekstityksen: käyttöliittymä kertoo
        # puutteesta heti eikä vasta vientivaroituksena.
        "generated_available": generated_source_available_cached(),
        "export_dialect": state.settings.export_dialect,
        "angles": [list(a) for a in state.settings.angles],
        # Historian ensimmäinen kohta syntyy ennen ensimmäistä leikkausta.
        "insert_ids": [i.id for i in state.settings.inserts],
        # Mitatut oletukset käyttöliittymälle. Se merkitsee poikkeaman
        # suljetulle riville, ja poikkeaman on tultava samasta paikasta kuin
        # arvot itse — JavaScriptiin kirjoitettu kopio ajautuisi erilleen
        # hiljaa, ja silloin merkki näyttäisi väärää tai ei mitään.
        "audio_defaults": AudioSettings().to_json(),
        "global_defaults": Globals().to_json(),
        "video": _video_json(state),
        # Puhe kuvasta: kuka odottaa mittausta, kuinka pitkällä se on.
        "speech": state.speech_status(),
        # Palojen ylärajan ja automaattivalinnan on oltava käyttöliittymässä
        # sama luku kuin käsittelyssä: se riippuu koneesta, ei asetuksista.
        # Alustojen lukemat palvelimelta, jotta käyttöliittymä ja käsittely
        # puhuvat samoista luvuista eikä niitä ole kahdessa paikassa.
        "loudness_targets": LOUDNESS_TARGETS,
        "cores": os.cpu_count() or 1,
        "workers_auto": chain.worker_count(),
        "render": dict(state.render_progress),
        "mix": {
            "progress": state.mix_progress,
            "ready": len(state.mix_result.replacements),
            "room": len(state.mix_result.room),
            "skipped": state.mix_result.skipped,
            # Käyttöliittymä erottaa tästä kaksi tilannetta jotka näyttävät
            # muuten samalta: ajo joka teki työtä ja ajo jolla ei ollut
            # mitään tehtävää.
            "processed": state.mix_result.processed,
            "program_trim": state.mix_result.program_trim,
            **state.mix_freshness(),
            "gains": state.mix_result.gains,
            "errors": list(state.mix_result.errors.values()),
        },
        "audio_preview": state.audio_preview,
        "error": state.load_error,
    }


def create_app(state: AppState, host: str = "127.0.0.1") -> FastAPI:
    """Rakentaa sovelluksen annetun tilan ympärille.

    Tila annetaan ulkoa, jotta testit voivat ajaa saman rajapinnan ilman
    palvelinprosessia.
    """
    app = FastAPI(title="autoraffkat", docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def use_language(request, call_next):
        """Kieli pyynnön kontekstiin ennen kuin mitään viestejä syntyy."""
        i18n.set_language(state.language)
        return await call_next(request)

    @app.middleware("http")
    async def only_own_page(request, call_next):
        """Vain oma sivu ja paikalliset asiakkaat: rajapinta koskee levyyn."""
        if localweb.refused(request.method, request.url.path, request.headers, host):
            return JSONResponse({"detail": "Forbidden"}, status_code=403,
                                headers=localweb.RESPONSE_HEADERS)
        response = await call_next(request)
        response.headers.update(localweb.RESPONSE_HEADERS)
        return response

    @app.post("/api/language")
    def set_language(payload: dict):
        """Käyttöliittymän kieli. Tallentuu asetuksiin ja periytyy jaksosta
        toiseen, kuten muutkin asetukset."""
        state.language = i18n.normalise(payload.get("language"))
        i18n.set_language(state.language)
        with state.lock:
            state.settings.language = state.language
            # Kieli ei ole tallentamisen arvoinen virhe. Ilman projektia ei
            # ole mihin tallentaa: kielinappi kaatui tyhjässä sovelluksessa.
            if state.xml_path:
                with contextlib.suppress(OSError):
                    project.save(state.xml_path, state.settings)
        return {"language": state.language, "languages": list(LANGUAGES)}

    @app.get("/")
    def index():
        """Käyttöliittymän sivu, tyyli ja skripti muokkausajalla versioituna.

        Ilman versiota selain tarjoilee vanhaa tyyliä uuden skriptin kanssa, ja
        tulos on rikkinäinen tavalla jota kukaan ei osaa yhdistää välimuistiin.
        """
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        for name in (
            "app.js",
            "player.js",
            "shell.js",
            "sync_timeline.js",
            "native_menu.js",
            "shortcuts.js",
            "i18n.js",
            "style.css",
            "selkea.css",
            "theme.js",
            "accent.js",
            "favicon.ico",
            "favicon.png",
            "favicon.svg",
            "apple-touch-icon.png",
            "icon.png",
        ):
            static_file = STATIC_DIR / name
            if static_file.exists():
                stamp = int(static_file.stat().st_mtime)
                html = html.replace(f"/static/{name}", f"/static/{name}?v={stamp}")
        return Response(html, media_type="text/html")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        """Selainten vakiokuvake juuripolusta."""
        fav = STATIC_DIR / "favicon.ico"
        if fav.is_file():
            return FileResponse(fav, media_type="image/x-icon")
        return Response(status_code=404)

    @app.get("/apple-touch-icon.png", include_in_schema=False)
    @app.get("/apple-touch-icon-precomposed.png", include_in_schema=False)
    def apple_touch_icon():
        """Kuvake iOS/macOS-selainpikakuvakkeille."""
        icon = STATIC_DIR / "apple-touch-icon.png"
        if icon.is_file():
            return FileResponse(icon, media_type="image/png")
        return Response(status_code=404)

    @app.get("/api/thumb")
    def thumb(track: str):
        """Ruutu raidan kuvasta. Puretaan vasta pyydettäessä.

        Kulmien nimet ovat ``1``, ``2`` ja ``3``, joten roolituksen tekeminen
        ilman kuvaa on arvailua. Purku on ffmpegiä, joten se ei kuulu
        latausvaiheeseen — selain pyytää nämä omaan tahtiinsa.
        """
        if state.timeline is None:
            raise HTTPException(404, t("export.not_loaded"))
        for item in state.timeline.track_media(track):
            path = thumbs.for_item(item)
            if path:
                # Välimuistin avain sisältää muokkausajan, joten sisältö ei
                # muutu saman URLin alla.
                return FileResponse(
                    path,
                    media_type="image/jpeg",
                    headers={"Cache-Control": "max-age=86400"},
                )
        return Response(status_code=404)

    @app.get("/api/defaults")
    def defaults():
        """Tehdasasetukset. Säätimiä on paljon, ja perintä vie huonon arvon
        seuraavaan jaksoon — ilman paluuta siitä ei pääse takaisin."""
        return {"globals": Globals().to_json(), "audio": AudioSettings().to_json()}

    @app.get("/api/plugins")
    def list_plugins():
        """Asennetut VST3- ja AU-liitännäiset. Haetaan vasta pyydettäessä."""
        return {"plugins": chain.plugins()}

    @app.get("/api/plugin-params")
    def plugin_parameters(path: str = ""):
        """Yhden liitännäisen säätimet.

        Erillinen pyyntö liitännäisluettelosta, koska tämä lataa
        liitännäisen: se kestää sekunteja, eikä sitä saa tehdä 800:lle.
        """
        try:
            chain.require_installed(path)
            specs, total = editor.probe_specs(path)
        except ChainError as exc:
            # Rikkinäinen liitännäinen ei saa jäädä projektiin: muuten virhe
            # (tai kaatuminen) toistuu joka avauksella.
            with state.lock:
                audio = state.settings.audio
                if path and audio.plugin_path == path:
                    audio.plugin_path = ""
                    audio.plugin_state = ""
                    audio.plugin_params = {}
                    if state.xml_path:
                        project.save(state.xml_path, state.settings)
            raise HTTPException(400, str(exc)) from exc
        return {"params": specs, "total": total}

    @app.get("/api/earshot")
    def earshot_state():
        """Puuttuuko Earshot tai onko se vanha, ja onko asennus kesken."""
        job = dict(state.earshot_job)
        # Kesken asennuksen ohjelma on puolikas, joten siltä ei kysytä mitään.
        return ({"state": "installing"} if job["running"] else earshot.state()) | job

    @app.post("/api/earshot/install")
    def install_earshot():
        """Asentaa tai päivittää Earshotin samalla rivillä joka on READMEssä."""
        with state.lock:
            if state.mix_progress.get("running"):
                raise HTTPException(409, t("audio.earshot_in_use"))
            if state.earshot_job["running"]:
                raise HTTPException(409, t("audio.earshot_installing"))
            state.earshot_job = {"running": True, "error": ""}
            stop = state.earshot_stop = threading.Event()

        def work():
            error = ""
            try:
                earshot.install(cancelled=stop.is_set)
            except earshot.InstallCancelled:
                pass  # käyttäjä perui: tila kertoo mitä koneella on
            except Exception as exc:  # säikeen virhe näkyisi vain ikuisena odotuksena
                error = str(exc)
            state.earshot_job = {"running": False, "error": error}

        # Kieli on ContextVarissa, jota uusi säie ei peri.
        threading.Thread(target=contextvars.copy_context().run, args=(work,), daemon=True).start()
        return {"ok": True}

    @app.post("/api/earshot/cancel")
    def cancel_earshot():
        """Lopettaa asennuksen. Ladattaessa peruttu päivitys jättää vanhan ennalleen."""
        state.earshot_stop.set()
        return {"ok": True}

    @app.post("/api/plugin-editor")
    def plugin_editor():
        """Avaa liitännäisen oman ikkunan ja tallettaa sen jättämän tilan.

        Lapsiprosessissa, koska ``show_editor`` on kutsuttava pääsäikeestä
        ja se **estää** sen kunnes ikkuna suljetaan — palvelimen pääsäie
        ajaa tapahtumasilmukkaa. Sama syy kuin käsittelyllä, ks.
        ``speechmix.editor``.

        Tämä on ainoa tie liitännäisen malliin: dxRevive julkaisee neljä
        parametria, eikä mallin valinta ole yksikään niistä.
        """
        audio = state.settings.audio
        try:
            chain.require_installed(audio.plugin_path)
            result = editor.open_editor(
                audio.plugin_path, audio.plugin_params, audio.plugin_state
            )
        except ChainError as exc:
            raise HTTPException(400, str(exc)) from exc
        with state.lock:
            audio.plugin_state = result.state
            merged = dict(audio.plugin_params)
            merged.update(_plugin_params(result.params))
            audio.plugin_params = merged
        project.save(state.xml_path, state.settings)
        return _state_json(state)

    @app.post("/api/speech")
    def start_speech():
        """Käynnistää (tai uusii virheen jälkeen) puheen mittauksen kuvasta."""
        with state.lock:
            state.start_measure_speech()
        return {"ok": True, "speech": state.speech_status()}

    @app.post("/api/video")
    def measure_video():
        """Käynnistää lähikuvien mittauksen taustalle.

        Painike eikä automaatti: purku on minuutteja, ja useimmiten
        reaktiokuvia ei haluta lainkaan. Tulos on levyllä välimuistissa,
        joten toinen ajo maksaa sekunteja.
        """
        if state.timeline is None or state.analysis is None:
            raise HTTPException(409, state.load_error or t("export.not_loaded"))
        if not state.progress.get("ready"):
            raise HTTPException(409, t("video.not_ready"))
        # Vastaus on **vain** mittauksen tila, ei koko tila. Koko tilan
        # palauttaminen houkutteli sijoittamaan sen selaimessa suoraan
        # `state`:en, jolloin juuri liikutettu säädin hyppäsi takaisin
        # siihen mitä palvelimelle oli ehditty tallentaa. Mittauksella ei
        # ole mitään sanottavaa asetuksista, joten se ei niitä palauta.
        state.start_measure_video()
        return {"video": _video_json(state)}

    @app.get("/api/state")
    def get_state():
        """Koko tila. Käyttöliittymä kysyy tämän avatessa ja edistymistä pollatessa."""
        return _state_json(state)

    @app.post("/api/media/inspect")
    def inspect_media(payload: dict):
        """Tarkistaa lähdemediat ja palauttaa kameraäänet synkan viitteiksi."""
        paths = (payload or {}).get("paths")
        if not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
            raise HTTPException(400, "Choose media files first.")
        try:
            # Vajaa valinta kelpaa: paneeli aukeaa, jotta puuttuva laji
            # voidaan lisätä toisesta hakemistosta. Arviointi ja tuonti
            # vaativat täyden valinnan omassa tarkistuksessaan.
            sources = media_import.inspect_media(paths, require_both=False)
        except media_import.MediaImportError as exc:
            raise HTTPException(400, str(exc)) from exc
        mics = {s.path for s in sources if s.has_audio and not s.has_video}
        with state.lock:
            state.media_paths = {source.path for source in sources}
            state.media_mics = mics
            state.media_preview_keys = set()
        return {
            "sources": [
                {
                    "path": source.path, "name": source.name,
                    "duration": float(source.duration),
                    "has_video": source.has_video, "has_audio": source.has_audio,
                    "width": source.width, "height": source.height,
                    # Kameran nimi on ehdotus vain ilman mikkejä (etätallenne).
                    "speaker": ("" if source.has_video and mics
                                else speaker_from_name(source.name, source.has_video)),
                }
                for source in sources
            ],
            "references": [
                source.path for source in sources if source.has_video and source.has_audio
            ],
        }

    def inspected(path: str) -> str:
        """Pyynnön polku vain, jos inspect on sen tarkistanut."""
        with state.lock:
            known = {p: p for p in state.media_paths}
        real = known.get(path)
        if real is None:
            # Palvelimen tallentama merkkijono, ei pyynnön (CodeQL).
            raise HTTPException(400, t("media.inspect_first"))
        return real

    @app.get("/api/angles/frame")
    def angle_frame(track: str, t: float):
        """Yhden kameran ruutu aikajanan hetkellä ``t``: kulman valintaa varten."""
        timeline = state.timeline
        found = next((x for x in (timeline.tracks if timeline else [])
                      if x.key == track and x.has_video), None)
        if found is not None:
            for item in timeline.track_media(found.key):
                for p in item.placements:
                    if p.offset <= t < p.end:
                        at = float(p.start - item.asset_start - p.offset) + t
                        image = thumbs.frame(item.path, at)
                        if image:
                            return FileResponse(image, media_type="image/jpeg")
        raise HTTPException(404, tr("media.preview_not_found"))

    @app.get("/api/seats/frame")
    def seats_frame(media: str, at: float):
        """Ruutu istujien nimeämiseen: aikajanan oma kuvatiedosto avaimella,
        kohdasta jossa kasvoja näkyy eniten. Polkua ei oteta pyynnöstä."""
        timeline = state.timeline
        item = timeline.media_by_key().get(media) if timeline is not None else None
        if item is None or not item.has_video or not item.path:
            raise HTTPException(404, t("media.preview_not_found"))
        image = thumbs.frame(item.path, max(0.0, float(at)))
        if not image:
            raise HTTPException(404, t("media.preview_not_found"))
        return FileResponse(image, media_type="image/jpeg",
                            headers={"Cache-Control": "max-age=86400"})

    @app.get("/api/media/thumb")
    def media_thumb(path: str):
        """Tuontinäkymän kameran kuva, jotta tietää keitä siinä näkyy."""
        real = inspected(path)
        image = thumbs.thumbnail(real, float(probe.info(real).get("duration") or 0.0))
        if not image:
            raise HTTPException(404, t("media.preview_not_found"))
        return FileResponse(image, media_type="image/jpeg")

    @app.get("/api/media/sample")
    def media_sample(path: str):
        """Kymmenen sekuntia pelkkää tätä mikkiä kohdasta jossa sen omistaja puhuu.

        Ennen synkkaa mikit oletetaan samasta tallentimesta (yhteinen alku).
        """
        real = inspected(path)
        with state.lock:
            others = [p for p in state.media_mics if p != real]
        try:
            own = envelope_for(real, cache_dir=cache_dir())
            rest = [envelope_for(p, cache_dir=cache_dir()) for p in others]
            start = media_import.solo_start(own, rest, int(10.0 / HOP)) * HOP
            done = subprocess.run(
                [get_binary_path("ffmpeg"), "-v", "error", "-ss", f"{start:.2f}",
                 "-t", "10", "-i", real, "-vn", "-ac", "1", "-ar", "22050",
                 "-f", "wav", "pipe:1"],
                capture_output=True, timeout=60, check=True)
        except Exception as exc:
            raise HTTPException(400, str(exc)) from exc
        return Response(done.stdout, media_type="audio/wav")

    @app.post("/api/media/estimate", status_code=202)
    def estimate_media(payload: dict):
        """Käynnistää ääniverhojen purun taustalla ja palauttaa heti."""
        body = payload or {}
        paths = body.get("paths")
        reference = body.get("reference")
        window = body.get("window", "auto")
        if not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
            raise HTTPException(400, "Choose media files first.")
        if window != "auto" and window != "full":
            try:
                window = float(window)
            except (TypeError, ValueError):
                raise HTTPException(400, t("media.invalid_sync_window")) from None
            if window <= 0:
                raise HTTPException(400, t("media.invalid_sync_window"))
        try:
            sources = media_import.inspect_media(paths)
        except media_import.MediaImportError as exc:
            raise HTTPException(400, str(exc)) from exc
        valid_references = {source.path for source in sources if source.has_video and source.has_audio}
        if reference not in valid_references:
            raise HTTPException(400, "Choose a camera with reference audio.")
        request_key = (tuple(paths), reference, window)
        with state.lock:
            if state.media_sync["running"]:
                thread = state.media_sync_thread
                # None = säiettä ollaan juuri käynnistämässä.
                alive = thread is None or getattr(thread, "is_alive", lambda: True)()
                if alive:
                    if state.media_sync_request == request_key:
                        # Sama arvio on jo käynnissä (esim. sivu ladattiin
                        # uudelleen kesken ajon): liitytään siihen.
                        return {"accepted": True, "attached": True}
                    raise HTTPException(409, t("media.sync_busy"))
                # Säie on kuollut jättämättä tilaa siivottuna: vapautetaan.
            state.media_sync = {
                "running": True, "fraction": 0.0, "current": "", "ready": False,
                "error": "", "result": None,
            }
            state.media_sync_request = request_key
            state.media_sync_thread = None

        def report(current, fraction):
            with state.lock:
                state.media_sync.update(current=current, fraction=max(0.0, min(1.0, fraction)))

        def work():
            try:
                result = media_import.estimate_sync(
                    paths, reference_path=reference, progress=report, window=window
                )
                with state.lock:
                    state.media_sync.update(
                        running=False, fraction=1.0, current="", ready=True, result=result
                    )
            except BaseException as exc:
                with state.lock:
                    state.media_sync.update(running=False, error=str(exc) or type(exc).__name__, current="")

        thread = threading.Thread(target=work, name="media-sync-estimate", daemon=True)
        with state.lock:
            # Käynnistys lukon alla: käynnistämättömän säikeen is_alive() on
            # False, joten kilpaileva pyyntö luulisi sitä kuolleeksi ja
            # käynnistäisi toisen arvion (Devin-arvio 2026-11-18).
            state.media_sync_thread = thread
            thread.start()
        return {"accepted": True}

    @app.post("/api/media/preview")
    def media_preview(payload: dict):
        """Rendaa esikatselupätkän synkkausarvoilla kuunneltavaksi.

        kind: "all" (kaikki puhuvat samaan aikaan) tai "speaker" (yksi raita,
        target-polku). Pätkä valitaan aktiviteettimaskeista ja rendataan
        välimuistiin; samanlainen pyyntö palauttaa saman tiedoston.
        """
        body = payload or {}
        paths = body.get("paths")
        reference = body.get("reference")
        shifts = body.get("shifts")
        kind = body.get("kind", "all")
        target = body.get("target")
        if not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
            raise HTTPException(400, "Choose media files first.")
        if not isinstance(shifts, dict):
            raise HTTPException(400, t("media.needs_estimate"))
        if kind not in ("all", "speaker"):
            raise HTTPException(400, t("media.invalid_preview_kind"))
        # Tyypit ennen normalisointia: JSON-kenttä voi olla muukin kuin
        # merkkijono, eikä expanduser saa kaatua 500:ksi vaan vastata 400
        # kuten ennenkin. «all»-esikatselussa targetia ei käytetä lainkaan.
        if not isinstance(reference, str):
            raise HTTPException(400, t("media.choose_reference"))
        if kind == "speaker" and not isinstance(target, str):
            raise HTTPException(400, t("media.choose_track"))
        # Polut normalisoidaan kuten inspect_mediassa: selain voi pitää
        # alkuperäiset (suhteelliset) polut, ja vertailun onnistuminen ei
        # saa riippua siitä kumpaan muotoon ne kirjoitettiin.
        paths = [os.path.abspath(os.path.expanduser(path)) for path in paths]
        reference = os.path.abspath(os.path.expanduser(reference))
        if kind == "speaker":
            target = os.path.abspath(os.path.expanduser(target))
        shifts = {os.path.abspath(os.path.expanduser(path)): value
                  for path, value in shifts.items()}
        if kind == "speaker" and target not in paths:
            raise HTTPException(400, t("media.choose_track"))
        with state.lock:
            known_paths = set(state.media_paths)
        if not set(paths) <= known_paths:
            # Esikatselu palauttaa rendattua sisältöä ladattavaksi, joten
            # mielivaltaisia polkuja ei hyväksytä: vain inspect-kutsussa
            # tarkistetut tiedostot kelpaavat.
            raise HTTPException(400, t("media.inspect_first"))
        try:
            sources = media_import.inspect_media(paths)
        except media_import.MediaImportError as exc:
            raise HTTPException(400, str(exc)) from exc
        if reference not in {src.path for src in sources if src.has_video and src.has_audio}:
            raise HTTPException(400, t("media.choose_reference"))
        try:
            envelopes = {
                src.path: envelope_for(src.path, cache_dir=cache_dir())
                for src in sources if src.has_audio
            }
        except Exception as exc:
            raise HTTPException(400, str(exc)) from exc
        tracks = [
            {"path": src.path, "shift_seconds": float(shifts.get(src.path, 0.0))}
            for src in sources if src.path != reference and src.has_audio
        ]
        spans = media_import.pick_preview_spans(envelopes, reference, tracks)
        if kind == "all":
            start = spans["all"]
            duration = spans["all_seconds"]
            target_key = ""
        else:
            start = spans["per_speaker"].get(target, 0.0)
            duration = spans["speaker_seconds"]
            target_key = target
        shift_map = {src.path: float(shifts.get(src.path, 0.0)) for src in sources if src.has_audio}
        ordered_paths = [
            reference,
            *[src.path for src in sources if src.path != reference and src.has_audio],
        ]
        # Aikaleimoja varten statataan vain inspect-vaiheessa tarkistetut
        # polut, ja arvo haetaan palvelimen tallentamasta joukosta eikä
        # pyynnön merkkijonoja käytetä polkuna sellaisenaan (CodeQL).
        with state.lock:
            checked_paths = {path: path for path in state.media_paths}
        try:
            stamps = {}
            for path in ordered_paths:
                checked = checked_paths.get(path)
                if checked is None:
                    raise HTTPException(400, t("media.inspect_first"))
                info = os.stat(checked)
                stamps[path] = [info.st_size, info.st_mtime_ns]
        except OSError as exc:
            raise HTTPException(400, t("media.not_readable", error=exc)) from exc
        key = media_import.preview_cache_key(
            ordered_paths, reference, shift_map, kind, target_key,
            start, duration, stamps=stamps,
        )
        # Avain on sha1-tiiviste, mutta CodeQL:n polkuinjektiosuojaus
        # kirjoitetaan suoraksi kuten #212:ssä: ei ylöspäin osoittavia osia.
        if ".." in key.replace("\\", "/").split("/"):
            raise HTTPException(500, t("media.invalid_preview_key"))
        out_dir = os.path.join(cache_dir(), "esikatselu")
        os.makedirs(out_dir, exist_ok=True)
        out_path = os.path.join(out_dir, f"{key}.mp4")
        if not os.path.exists(out_path):
            try:
                media_import.render_preview_clip(
                    ordered_paths, reference, shift_map, start, duration, out_path,
                )
            except Exception as exc:
                raise HTTPException(500, t("media.preview_failed", error=exc)) from exc
        with state.lock:
            state.media_preview_keys.add(key)
        return {
            "url": f"/api/media/preview/{key}.mp4",
            "start": start,
            "duration": duration,
        }

    @app.get("/api/media/preview/{name}")
    def media_preview_file(name: str):
        """Palauttaa rendatun esikatselun välimuistista."""
        if not re.fullmatch(r"[0-9a-f]{40}\.mp4", name):
            raise HTTPException(400, t("media.invalid_preview_name"))
        with state.lock:
            registered = {key: key for key in state.media_preview_keys}
        key = registered.get(name[:-4])
        if key is None:
            raise HTTPException(404, t("media.preview_not_found"))
        # Polku rakennetaan palvelimen rekisteröimästä avaimesta eikä
        # pyynnön merkkijonosta käytetä polkuna sellaisenaan (CodeQL).
        out_path = os.path.join(cache_dir(), "esikatselu", f"{key}.mp4")
        if not os.path.exists(out_path):
            raise HTTPException(404, t("media.preview_not_found"))
        return FileResponse(out_path, media_type="video/mp4")

    @app.post("/api/media/import")
    def import_media(payload: dict):
        """Kirjoittaa käyttäjän tarkistamilla siirroilla lähde-FCPXML:n."""
        body = payload or {}
        paths, shifts = body.get("paths"), body.get("shifts")
        if not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
            raise HTTPException(400, "Choose media files first.")
        if not isinstance(shifts, dict):
            raise HTTPException(400, "Review the sync offsets before importing.")
        try:
            path = media_import.write_source_project(paths, shifts)
        except (media_import.MediaImportError, TypeError, ValueError) as exc:
            raise HTTPException(400, str(exc)) from exc
        _remember_media_sync(path, shifts, body.get("sync"))
        return {"path": path}

    @app.post("/api/reload")
    def reload_xml():
        """Lukee lähde-XML:n uudestaan levyltä, esimerkiksi uuden viennin jälkeen."""
        state.load()
        return _state_json(state)

    @app.post("/api/open")
    def open_xml(payload: dict):
        """Avaa toisen XML-tiedoston tai paketin."""
        path = str((payload or {}).get("path") or "").strip()
        if not path or not os.path.exists(path):
            raise HTTPException(
                400, t("read.file_missing", path=path or "(polku puuttuu)")
            )
        # Lukko on load():n sisällä, eikä threading.Lock ole rekursiivinen:
        # sen ottaminen tässä jumitti avauksen ikuisesti. Pyyntö ei palannut,
        # ja koska load() nollaa edistymisen ennen lukkoa, käyttöliittymä jäi
        # lukemaan «verhokäyrät 0/0» loputtomiin.
        # Paketti on hakemisto, ja juuri sen polun sekä pywebview'n dialogi
        # että Finder palauttavat: .fcpxmld on Finderille tiedosto. Ilman
        # tätä avaus kaatui «[Errno 21] Is a directory».
        try:
            state.xml_path = pick.resolve(path)
        except ValueError as exc:
            raise HTTPException(400, t("read.path_forbidden", path=path)) from exc
        state.load()
        return _state_json(state)

    @app.post("/api/pick")
    def pick_xml():
        """Finderin valintaikkuna palvelimen puolelta.

        Selaimessa ei ole tiedostovalitsinta joka antaisi polun: <input type=
        "file"> antaa sisällön muttei sijaintia, ja koko työkalu toimii
        poluilla. Natiivi-ikkunassa tämän hoitaa pywebview, selaimessa ei
        mikään — siksi ikkuna avataan täällä. Palvelin on aina samalla
        koneella kuin selain, joten ikkuna aukeaa oikealle näytölle.
        """
        if not pick.has_native_picker():
            return {"path": "", "unavailable": True}
        start = os.path.dirname(state.xml_path) if state.xml_path else ""
        return {"path": pick.native(start, force=True) or ""}

    @app.post("/api/pick-media")
    def pick_media():
        """Avaa kamerat ja mikrofonit yhtä aikaa valitsevan dialogin."""
        if not pick.has_native_picker():
            return {"paths": [], "unavailable": True}
        start = os.path.dirname(state.xml_path) if state.xml_path else ""
        return {"paths": pick.native_many(start, force=True)}

    @app.post("/api/pick-file")
    def pick_file(payload: dict | None = None):
        """Yhden mediatiedoston valintaikkuna: paketin kortit ja pohjat.

        Otsikko tulee asiakkaalta, joten se rajataan lyhyeksi tekstiksi eikä
        mene sellaisenaan AppleScriptiin (lainausmerkit ja kenoviivat pois).
        """
        if not pick.has_native_picker():
            return {"path": "", "unavailable": True}
        raw = (payload or {}).get("title")
        title = raw if isinstance(raw, str) else ""
        title = "".join(ch for ch in title if ch.isprintable() and ch not in '"\\')[:80]
        start = os.path.dirname(state.xml_path) if state.xml_path else ""
        chosen = pick.native_file(start, title or "Valitse tiedosto", force=True) or ""
        token = ""
        media = _insert_media_path(chosen) if chosen else ""
        if media:
            token = uuid.uuid4().hex
            with state.lock:
                state.picked[token] = media
        return {"path": chosen, "token": token}

    @app.post("/api/pick-folder")
    def pick_folder():
        """Järjestelmän hakemistovalintaikkuna palvelimen puolelta."""
        if not pick.has_native_picker():
            return {"path": "", "unavailable": True}
        start = os.path.dirname(state.xml_path) if state.xml_path else ""
        return {"path": pick.native_folder(start, force=True) or ""}

    @app.post("/api/relink")
    def relink_files(payload: dict | None = None):
        """Etsii ja uudelleenlinkittää puuttuvat mediatiedostot."""
        if state.timeline is None:
            raise HTTPException(409, state.load_error or t("export.not_loaded"))
        search_dir = str((payload or {}).get("search_dir") or "").strip()
        from ..relink import relink_timeline

        relinked = relink_timeline(
            state.timeline,
            search_dir=search_dir if search_dir else None,
            xml_path=state.xml_path,
        )
        if relinked:
            with state.lock:
                if state.analysis:
                    for k in relinked:
                        state.analysis.errors.pop(k, None)
            threading.Thread(target=state._analyze, daemon=True).start()
        return {
            "ok": True,
            "relinked": len(relinked),
            "items": relinked,
        }

    @app.post("/api/settings")
    def post_settings(payload: dict):
        """Ottaa säätimet vastaan, ajaa päätöksen ja tallentaa asetukset.

        Tämä on silmukan kuuma polku: kutsutaan jokaisesta liukusäätimen
        liikkeestä, joten tässä ei saa tehdä muuta kuin päätöskerros ja pieni
        JSON-kirjoitus.
        """
        with state.lock:
            state.apply(payload)
            result = state.compute()
            result.pop("_grid", None)
            # Nimi seuraa säätimiä, joten ruudulla näkyvä polku muuttuu niiden
            # mukana. Muuten se lupaisi tiedostoa jota vienti ei kirjoita.
            result["output_path"] = project.next_output_path(
                state.xml_path, project.name_tag(state.settings)
            )
            try:
                project.save(state.xml_path, state.settings)
            except OSError as exc:
                result.setdefault("problems", []).append(
                    t("export.settings_failed", error=exc)
                )
        return result

    @app.post("/api/inserts")
    def add_insert(payload: dict):
        """Lisää insertin: kuva tai video ohjelma-ajan hetkeen (sekunteja rajan alusta)."""
        from .. import insert_plan as plan_mod
        kind = payload.get("kind")
        if kind not in (overlays_mod.KIND_IMAGE, overlays_mod.KIND_VIDEO):
            raise HTTPException(400, t("insert.bad_kind"))
        # Polku tulee valitsimelta (palvelimen muistista), ei pyynnöstä.
        path = state.picked.get(str(payload.get("token") or ""), "")
        if not path:
            raise HTTPException(400, t("insert.pick_first"))
        info = probe.info(path)
        if not info.get("video"):
            raise HTTPException(400, t("insert.bad_file", path=path))
        try:
            when = float(payload.get("time"))
            length = float(payload.get("duration") or 0.0)
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, t("insert.bad_time")) from exc
        if kind == overlays_mod.KIND_VIDEO:
            length = float(info.get("duration") or 0.0)
        if length <= 0:
            raise HTTPException(400, t("insert.no_duration"))
        with state.lock:
            if state.settings.globals.vertical:
                raise HTTPException(400, t("insert.horizontal_only"))
            result = state.compute()
            if not result.get("ok"):
                raise HTTPException(409, t("insert.not_ready"))
            _grid, ps, pe, decision = result["_grid"]
            lo, _hi = state.resolve_program_range(ps, pe)
            segs = plan_mod.plan_segments(decision.segments, float(lo))
            anchor = plan_mod.anchor_for(segs, when, float(lo))
            if anchor is None:
                raise HTTPException(400, t("insert.outside"))
            if kind == overlays_mod.KIND_VIDEO:
                try:
                    overlays_mod.require_decodable(
                        probe._run(path), _trial_decode(path))
                except Refused as exc:
                    raise HTTPException(400, str(exc)) from exc
            ins = Insert(
                id=uuid.uuid4().hex[:8], kind=kind, path=path,
                anchor_file=anchor[0], anchor_time=anchor[1], hint_time=when,
                duration=length,
            )
            state.settings.inserts.append(ins)
            state.compute()  # täyttää raportin samalla
            try:
                project.save(state.xml_path, state.settings)
            except OSError as exc:
                raise HTTPException(400, str(exc)) from exc
            fresh = state.compute()
            fresh.pop("_grid", None)
        return {"ok": True, "id": ins.id, "inserts": fresh.get("inserts", [])}

    @app.delete("/api/inserts/{insert_id}")
    def remove_insert(insert_id: str):
        with state.lock:
            kept = [i for i in state.settings.inserts if i.id != insert_id]
            if len(kept) == len(state.settings.inserts):
                raise HTTPException(404, t("insert.unknown"))
            return replace_inserts(kept)

    @app.post("/api/inserts/restore")
    def restore_inserts(payload: dict):
        """Kumous ja uudelleen: insertit täsmälleen näiksi tunnisteiksi, tässä järjestyksessä."""
        ids = payload.get("ids")
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise HTTPException(400, t("insert.unknown"))
        with state.lock:
            known = state.removed_inserts.get(state.xml_path, {}) | {
                i.id: i for i in state.settings.inserts}
            if any(i not in known for i in ids):
                raise HTTPException(404, t("insert.unknown"))
            return replace_inserts([known[i] for i in dict.fromkeys(ids)])

    def replace_inserts(kept: list) -> dict:
        """Vaihtaa listan, tallettaa sen ja muistaa pois jääneet. Kutsuja pitää lukkoa."""
        before, left = state.settings.inserts, {i.id for i in kept}
        state.settings.inserts = kept
        try:
            project.save(state.xml_path, state.settings)
        except OSError as exc:
            state.settings.inserts = before
            raise HTTPException(400, str(exc)) from exc
        state.removed_inserts.setdefault(state.xml_path, {}).update(
            {i.id: i for i in before if i.id not in left})
        fresh = state.compute()
        fresh.pop("_grid", None)
        return {"ok": True, "inserts": fresh.get("inserts", [])}

    @app.post("/api/export")
    def export(payload: dict | None = None):
        """Kirjoittaa leikatun FCPXML:n uutena tiedostona lähteen viereen.

        Ottaa säätimet vastaan samassa pyynnössä, jotta vienti käyttää varmasti
        sitä mitä ruudulla näkyy eikä edellistä tallennettua tilaa.
        """
        want_render = bool((payload or {}).get("render"))
        # Vientikohde: «resolve» = littanaan FCPXML 1.9 (DaVinci Resolve).
        requested = (payload or {}).get("dialect")
        if requested is not None and requested not in ("fcp", "resolve"):
            raise HTTPException(400, t("export.bad_dialect"))
        if want_render and state.render_progress.get("running"):
            raise HTTPException(409, t("render.busy"))
        shot_list: list | None = [] if want_render else None
        with state.lock:
            if payload:
                state.apply(payload)
            dialect = state.settings.export_dialect
            if (dialect == "resolve" and state.timeline is not None
                    and state.timeline.multicams):
                # Monikameralähteen littanaus (raidat -> osien tiedostot,
                # ääniautomaatio, läpimenevä ääni) puuttuu vielä; hiljainen
                # virheellinen vienti olisi pahempi kuin selvä kieltäytyminen.
                raise HTTPException(400, t("export.resolve_multicam"))
            result = state.compute()
            if not result.get("ok"):
                return JSONResponse(
                    {"ok": False, "problems": result.get("problems", [])},
                    status_code=400,
                )
            _grid, program_start, program_end, decision = result["_grid"]
            program_start, program_end = state.resolve_program_range(program_start, program_end)
            assert state.timeline is not None
            roles = state._roles()
            mic_tracks: list[tuple[str, str]] = []
            for name in roles.speakers:
                for key in roles.mics.get(name, []):
                    mic_tracks.append((key, name))
            out_path = project.next_output_path(
                state.xml_path, project.name_tag(state.settings)
            )
            # Final Cut näyttää projektin nimen, ei tiedostonimeä, joten
            # erotteleva osa on liitettävä siihen tai tuonnit ovat
            # selaimessa erottamattomia.
            shown_name = project.fcp_project_name(
                state.settings.globals.project_name,
                out_path,
                stamp=project.stamp_now(),
            )
            if os.path.abspath(out_path) == os.path.abspath(state.xml_path):
                raise HTTPException(400, t("export.would_overwrite"))
            if os.path.dirname(out_path).endswith(project.BUNDLE_EXT):
                # Paketti kuuluu Final Cutille. Jos polku joskus laskettaisiin
                # sinne, se on virhe eikä asia jota yritetään silti.
                raise HTTPException(400, t("export.inside_bundle"))
            try:
                # Käsitelty ääni otetaan mukaan jos se on olemassa ja
                # ajan tasalla. Vanhentunutta ei käytetä hiljaa.
                # Levyllä jo oleva käsitelty ääni mukaan: rooli on voinut
                # vaihtua avaamisen jälkeen, eikä painamatta jäänyt nappi saa
                # olla syy siihen että vienti viittaa raakaan ääneen.
                state.adopt_mix()
                result = (
                    state.mix_result
                    if state.settings.audio.enabled
                    else mix.MixResult()
                )
                replacements = {
                    k: v for k, v in result.replacements.items() if os.path.exists(v)
                }
                room = [(k, v) for k, v in result.room if os.path.exists(v)]
                # Ilman ulkoisia mikkejä kameran ääni on ohjelmaraita, myös
                # ilman käsittelyä: muuten leikkaus olisi äänetön.
                room += mix.programme_entries(
                    state.timeline, roles, state.settings.audio, state.mix_result)
                warnings = _audio_warnings(state, roles, replacements)

                # Reaktiokuvat omalle lanelleen, ks. CLAUDE.md. Asetus
                # päällä ja lopputuloksessa ei mitään on tässä projektissa
                # tuttu vika, joten kumpikin tyhjä tapaus kerrotaan: ei
                # mittauksia, ja mittaukset mutta ei läpäisijöitä.
                # Vaimennus menee vientiin käyränä eikä tiedostoihin, joten
                # «asetus päällä, tuloksessa ei mitään» ei saa jäädä hiljaa —
                # se on tässä projektissa toistuva vika, ja nyt se osuisi
                # kohtaan jota ei kuule ennen kuin miksaa Final Cutissa.
                ducks = mix.duck_envelopes(
                    _grid, state.settings.audio, float(program_start)
                )
                silence_curves = silence.silence_envelopes(
                    _grid, state.settings.audio
                )
                ducks = silence.merge_envelopes(ducks, silence_curves)
                silence_spans = silence.dead_air_spans(
                    _grid, state.settings.audio.silence_min_gap
                ) if state.settings.audio.silence_pass else []
                if state.settings.audio.silence_pass and not silence_spans:
                    warnings.append(t("export.silence_none"))
                if (state.settings.audio.duck
                        and state.settings.audio.duck_db < 0 and not ducks):
                    warnings.append(t("export.duck_none"))
                # Häivytys samaan käyrään: se on tasopäätös ketjun jälkeen
                # niin kuin vaimennuskin, eikä siksi tarvitse omaa rakennetta
                # vientiin. Rajat tulevat puheentunnistuksesta, jotta liuku
                # jää hiljaisuuteen eikä syö ensimmäistä sanaa.
                ducks = mix.program_fades(
                    _grid, float(program_start), float(program_end), ducks
                )

                # Panorointi päällä mutta tuloksessa ei mitään: sama
                # vikaluokka kuin reaktioilla, ja se osui tähän oikeasti —
                # irrotettu medialevy jätti istumajärjestyksen tyhjäksi ja
                # vienti kirjoitti nolla panorointia sanomatta mitään.
                if state.settings.globals.panning and not state.pans_now():
                    warnings.append(t("export.pan_none"))

                shots = state.reactions_now(_grid, roles, program_start,
                                            decision)
                if state.settings.globals.reactions and not shots:
                    warnings.append(t("video.none_measured")
                                    if not state.video_tables
                                    else t("video.no_candidates"))

                # Leikkaus liikkeeseen päällä mutta mittaamatta: vienti
                # käyttää alkuperäisiä leikkauksia sanomatta mitään — sama
                # vikaluokka kuin reaktioiden «päällä mutta tyhjä».
                if (state.settings.globals.cut_on_movement
                        and not state.motion_tables):
                    warnings.append(t("export.motion_unmeasured"))

                # Tahdinapaisu päällä mutta tahtia ei tiedetä: sama vika-
                # luokka kuin liikkeellä — vienti käyttää napaisemattomia
                # leikkauksia, eikä sitä näe kuvasta.
                if (state.settings.globals.beat_snap
                        and state.settings.beds.beat_grid() is None):
                    warnings.append(t("export.beat_no_grid"))

                # Pystyviennin kehystys: sama kahden tyhjän tapauksen sääntö.
                # Mittaamaton jakso saa letterboxin, mutta kokonaan hiljainen
                # tulos olisi «toimiva vienti joka ei tehnyt mitään», ja se
                # kerrotaan eri sanoin kuin tyhjä mittaus.
                reframer = None
                framed = 0
                segments = decision.segments
                if state.settings.globals.vertical:
                    closes = reframe.close_up_tables(
                        state.video_tables, state.timeline, roles)
                    # Laaja ja ryhmäkuva rajataan puhujaan: kuva pilkotaan
                    # puhujan mukaan ja kukin pala kehystetään hänen
                    # kasvoilleen, jos hänet tunnistettiin siitä tiedostosta.
                    found, covered = state.crowd_seats(_grid, roles)
                    followed = {
                        key: people for key, people in covered.items()
                        if any(i.key in found for i in state.timeline.track_media(key))
                    }
                    paired = state.settings.globals.vertical_layout == LAYOUT_PAIR
                    if paired:
                        # Parissa laajaa ei rajata, joten sen istujia ei
                        # tarvita: puhuja riittää valitsemaan lähikuvan alle.
                        followed.update({
                            key: people for key, people in covered.items()
                            if key == roles.wide_key or any(
                                s.key == key and s.context
                                for s in (getattr(roles, "shots", None) or []))
                        })
                    segments = reframe.focus_segments(
                        decision.segments, _grid, followed,
                        state.settings.globals.min_shot)
                    if paired:
                        from .. import autolayout

                        segments = autolayout.pair_wides(segments, roles)
                    # Kehystäjän oletuskehys on koko ruutu; asettelun
                    # paneelikuvat kysyvät paneelin kehyksellä itse
                    # (``from_item(frame=…)``), koska samassa viennissä on
                    # sekä paneeli- että koko ruudun kuvia.
                    reframer = reframe.Reframer(
                        closes, reframe.look(closes, state.timeline, roles),
                        crowd=found, crowd_tables=state.crowd_tables,
                        names=[lane.name for lane in _grid.speakers])
                    framed = reframe.framed_count(
                        reframer, state.timeline, segments)
                    if not state.video_tables:
                        warnings.append(t("export.vertical_unmeasured"))
                    elif not framed:
                        warnings.append(t("export.vertical_unframed"))
                if (state.settings.globals.movement
                        and state.settings.globals.movement_style == "shorts"):
                    # Shorts: pitkät lähikuvat punch-ineiksi puhujan
                    # painotuksissa, ks. movement.punch_segments.
                    from .. import movement as movement_mod

                    segments = movement_mod.punch_segments(segments, _grid)
                package_plan = _package_plan(
                    state, _grid, program_start, program_end, warnings,
                    _package_work_dir(state.xml_path, out_path),
                )
                insert_report = state.insert_plan_now(
                    decision, program_start, program_end)
                placements = insert_plan_mod.to_placements(
                    insert_report,
                    state.settings.inserts,
                    {i.path: probe.info(i.path) for i in state.settings.inserts},
                    state.timeline.frame_duration,
                )
                for entry in insert_report.report:
                    if entry.status != "kept":
                        warnings.append(t("insert.not_kept", id=entry.id,
                                          status=entry.status))
                if placements and not state.timeline.multicams:
                    warnings.append(t("insert.flat_not_written"))
                    placements_for_xml = []
                else:
                    placements_for_xml = placements
                _warn_missing_sources(state.timeline, warnings)
                gallery_stage = _gallery_stage(state.settings, segments, warnings)
                passthrough = _passthrough_tracks(state, mic_tracks)
                if passthrough and state.timeline.multicams:
                    names = {t.key: t.name for t in state.timeline.tracks}
                    warnings.append(t("export.passthrough",
                                      names=", ".join(names[k] for k in passthrough)))
                if state.timeline.multicams:
                    # Monikamerassa ulos tulee monikameraleikkaus: kuvakulman
                    # voi vaihtaa Final Cutissa jälkikäteen.
                    xml = build_multicam_fcpxml(
                        state.timeline,
                        segments,
                        mic_tracks,
                        program_start,
                        program_end,
                        shown_name,
                        replacements=replacements,
                        room=room,
                        settings=state.settings,
                        source=state.xml_path,
                        reactions=shots,
                        roles=roles,
                        pans=state.pans_now(),
                        ducks=ducks,
                        reframer=reframer,
                        shots=shot_list,
                        passthrough=passthrough,
                        package=package_plan,
                        inserts=placements_for_xml,
                        stage=gallery_stage,
                    )
                else:
                    # Hiljainen pudotus littanaan vientiin ei saa jäädä
                    # sanomatta: käyttäjä huomaa vasta Final Cutissa, ettei
                    # kuvakulmaa voi vaihtaa, ja syy (lähde on
                    # «Synkronoi klipit», ei monikameraklippi) ei näy siellä.
                    # Resolve-viennissä littana on tarkoitus; neuvo luoda
                    # monikameraklippi olisi ristiriidassa Resolve-vahdin kanssa.
                    if dialect != "resolve":
                        warnings.append(t("export.flat_no_multicam"))
                    xml = build_fcpxml(
                        {m.key: m for m in state.timeline.media},
                        segments,
                        mic_tracks,
                        state.timeline.frame_duration,
                        program_start,
                        program_end,
                        shown_name,
                        replacements=replacements,
                        room=room,
                        settings=state.settings,
                        source=state.xml_path,
                        reframer=reframer,
                        tc_start=state.timeline.tc_start,
                        shots=shot_list,
                        package=package_plan,
                        dialect=dialect,
                        gallery_keys=dict(getattr(roles, "closes", {}) or {}),
                        stage=gallery_stage,
                    )
                write_fcpxml(out_path, xml)
                state.remember(out_path)
            except (WriteError, OSError) as exc:
                raise HTTPException(400, str(exc)) from exc
            project.save(state.xml_path, state.settings)
            rendering = None
            if want_render:
                movie = os.path.splitext(out_path)[0] + ".mp4"
                state.remember(movie)
                job = state.render_job(shot_list, mic_tracks, replacements, room,
                                       ducks, program_start, program_end, movie,
                                       passthrough=passthrough,
                                       package=package_plan,
                                       overlays=insert_plan_mod.to_overlays(placements))
                # Käynnissä heti eikä vasta säikeessä: muuten vastauksen jälkeen
                # heti kysytty tila näyttäisi valmiilta, ja painike palaisi.
                state.render_progress.update({"running": True, "fraction": 0.0,
                                              "path": movie, "error": "",
                                              "stopped": False})
                threading.Thread(target=state.run_render, args=(job,), daemon=True).start()
                rendering = {"path": movie, "running": True}
        # Seuraavan viennin nimi mukaan: ruudulla näkyvä polku on juuri
        # kirjoitettu, ja ilman tätä se jäisi lupaamaan väärää tiedostoa.
        return {
            "render": rendering,
            "ok": True,
            "path": out_path,
            "cuts": len(decision.segments),
            "mixed": len(replacements),
            "room": len(room),
            "reactions": len(shots),
            "inserts": insert_plan_mod.rows(state.settings.inserts, insert_report),
            "warnings": warnings,
            "next_path": project.next_output_path(
                state.xml_path, project.name_tag(state.settings)
            ),
        }

    @app.post("/api/mix")
    def run_mix(payload: dict | None = None):
        """Käynnistää äänenkäsittelyn taustalle.

        Erillinen painike eikä osa vientiä: käsittely kestää minuutteja, ja
        vienti on silmukan nopea pää. Valmiit tiedokset jäävät levylle, joten
        seuraavat viennit käyttävät niitä ilman uutta ajoa.
        """
        if state.timeline is None:
            raise HTTPException(409, state.load_error or t("export.not_loaded"))
        if state.mix_progress.get("running"):
            return {"ok": True, "running": True}
        force = bool((payload or {}).get("force"))
        with state.lock:
            if payload:
                state.apply(payload)
            if (state.earshot_job["running"]
                    and state.settings.audio.plugin_path == earshot.SPEC):
                raise HTTPException(409, t("audio.earshot_installing"))
            state.settings.audio.enabled = True
            project.save(state.xml_path, state.settings)
        threading.Thread(target=state.run_mix, args=(force,), daemon=True).start()
        return {"ok": True, "running": True}

    @app.post("/api/render/stop")
    def stop_render():
        """Pysäyttää renderöinnin: ffmpegit lopetetaan, tiedostoa ei jää."""
        state.render_stop.set()
        return {"ok": True}

    @app.post("/api/mix/stop")
    def stop_mix():
        """Pysäyttää äänenkäsittelyn. Valmiit tiedostot jäävät käyttöön."""
        return {"ok": True, "stopped": state.stop_mix()}

    @app.post("/api/final-cut")
    def open_in_final_cut(payload: dict):
        """Avaa viedyn XML:n suoraan Final Cutissa.

        Vienti päättyy siihen että tiedosto on levyllä, ja seuraava askel on
        aina sen tuonti — polun kopioiminen käsin on turha välivaihe. ``open``
        antaa Final Cutille tuonti-ikkunan, ei siis riko mitään jos painallus
        oli vahinko.
        """
        path = _written_path(state, (payload or {}).get("path", ""))
        if sys.platform != "darwin":
            raise HTTPException(400, t("export.only_macos"))
        done = subprocess.run(["open", "-a", "Final Cut Pro", path],
                              check=False, capture_output=True, text=True)
        if done.returncode:
            # ``open`` kertoo syyn stderrissä; ilman tätä nappi näyttäisi
            # toimivan vaikka Final Cutia ei ole asennettu.
            raise HTTPException(400, done.stderr.strip() or t("export.no_fcp"))
        return {"ok": True}

    @app.post("/api/reveal")
    def reveal(payload: dict):
        """Näytä tiedosto Finderissa/tiedostonhallinnassa."""
        path = _written_path(state, (payload or {}).get("path", ""))
        if sys.platform == "darwin":
            subprocess.run(["open", "-R", path], check=False)
        elif sys.platform == "win32":
            subprocess.run(["explorer.exe", f"/select,{path}"], check=False)
        elif sys.platform.startswith("linux"):
            subprocess.run(["xdg-open", os.path.dirname(path) or "."], check=False)
        return {"ok": True}

    # --------------------------------------------------------------------------
    # Versioned v1 REST API for Automation and LLM Agents
    # --------------------------------------------------------------------------

    def _v1_error(status_code: int, code: str, message: str, details: dict | None = None) -> JSONResponse:
        return JSONResponse(
            status_code=status_code,
            content={"error": {"code": code, "message": message, "details": details or {}}},
        )

    @app.get("/api/v1/status")
    def api_v1_status():
        """Palvelimen ja ajetun projektin yleistila automaatiolle."""
        loaded = state.timeline is not None
        analysis_ready = bool(state.progress.get("ready"))
        video_measured = bool(state.video_tables)
        return {
            "service": "autoraffkat",
            "version": "1.0",
            "platform": sys.platform,
            "loaded": loaded,
            "xml_path": state.xml_path,
            "analysis_ready": analysis_ready,
            "video_measured": video_measured,
        }

    @app.get("/api/v1/project/inspect")
    def api_v1_inspect():
        """Tarkastele aikajanaa, raitoja ja asetuksia."""
        if state.timeline is None:
            return _v1_error(409, "PROJECT_NOT_LOADED", state.load_error or t("export.not_loaded"))
        tracks = [_track_json(state, tr) for tr in state.timeline.tracks]
        return {
            "xml_path": state.xml_path,
            "name": state.timeline.name,
            "kind": state.timeline.kind,
            "fps": round(float(1 / state.timeline.frame_duration), 3) if state.timeline.frame_duration else None,
            "tracks": tracks,
            "settings": {
                "globals": state.settings.globals.to_json(),
                "audio": state.settings.audio.to_json(),
                "tracks": {k: v.to_json() for k, v in state.settings.tracks.items()},
            },
        }

    @app.post("/api/v1/project/settings")
    def api_v1_settings(payload: dict):
        """Päivitä asetukset ja palauta leikkauspäätöksen tila."""
        if state.timeline is None or state.analysis is None:
            return _v1_error(409, "PROJECT_NOT_LOADED", state.load_error or t("export.not_loaded"))
        with state.lock:
            state.apply(payload)
            res = state.compute()
            res.pop("_grid", None)
            res["output_path"] = project.next_output_path(
                state.xml_path, project.name_tag(state.settings)
            )
            try:
                project.save(state.xml_path, state.settings)
            except OSError as exc:
                res.setdefault("problems", []).append(t("export.settings_failed", error=exc))
        return {
            "ok": res.get("ok", False),
            "problems": res.get("problems", []),
            "cuts_count": len(res.get("segments", [])),
            "output_path": res.get("output_path", ""),
        }

    @app.post("/api/v1/project/cut")
    def api_v1_cut(payload: dict | None = None):
        """Laske ja palauta leikkaukset ja leikkauslistat."""
        if state.timeline is None or state.analysis is None:
            return _v1_error(409, "PROJECT_NOT_LOADED", state.load_error or t("export.not_loaded"))
        with state.lock:
            if payload:
                state.apply(payload)
            res = state.compute()
            res.pop("_grid", None)
        return {
            "ok": res.get("ok", False),
            "segments": res.get("segments", []),
            "counts": res.get("counts", {}),
            "problems": res.get("problems", []),
        }

    @app.post("/api/v1/project/export")
    def api_v1_export(payload: dict | None = None):
        """Vie leikattu FCPXML levylle automaatiosta."""
        if state.timeline is None or state.analysis is None:
            return _v1_error(409, "PROJECT_NOT_LOADED", state.load_error or t("export.not_loaded"))
        try:
            exp_res = export(payload)
            if isinstance(exp_res, JSONResponse):
                return exp_res
            return exp_res
        except HTTPException as exc:
            return _v1_error(exc.status_code, "EXPORT_ERROR", exc.detail)

    def _versioned(name: str) -> str:
        html = (STATIC_DIR / name).read_text(encoding="utf-8")
        for asset in ("trailer.js", "native_menu.js", "shortcuts.js", "i18n.js", "style.css",
                      "selkea.css", "theme.js", "accent.js", "player.js", "favicon.png", "favicon.svg", "favicon.ico"):
            static_file = STATIC_DIR / asset
            if static_file.exists():
                stamp = int(static_file.stat().st_mtime)
                html = html.replace(f"/static/{asset}", f"/static/{asset}?v={stamp}")
        return html

    trailer_api.register(app, state, STATIC_DIR, _versioned)
    player_api.register(app, state)

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app
