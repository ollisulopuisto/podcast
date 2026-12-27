"""Koko putki: XML sisään, päätös, XML ulos. Vaatii ffmpegin."""

import os
import pathlib
import threading
import time
from fractions import Fraction
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest
from conftest import needs_ffmpeg
from fastapi.testclient import TestClient
from make_fixture import SPEECH_A, SPEECH_B

from autoraffkat.analysis import Analysis, analyze, build_grid, resolve_roles
from autoraffkat.decide import decide
from autoraffkat.finalcut.read import read_fcpxml
from autoraffkat.model import (
    ROLE_CLOSE,
    ROLE_MIC,
    ROLE_SHOT,
    ROLE_WIDE,
    Globals,
    TrackConfig,
)
from autoraffkat.project import ProjectSettings
from autoraffkat.server.app import AppState, create_app


def _tracks():
    return {
        "WIDE.mp4": TrackConfig(role=ROLE_WIDE),
        "CLOSE_A.mp4": TrackConfig(role=ROLE_CLOSE, speaker="Host"),
        "CLOSE_B.mp4": TrackConfig(role=ROLE_CLOSE, speaker="Guest"),
        "MIC_A.wav": TrackConfig(role=ROLE_MIC, speaker="Host"),
        "MIC_B.wav": TrackConfig(role=ROLE_MIC, speaker="Guest"),
    }


def angle_at(segments, seconds):
    for seg in segments:
        if seg.start <= seconds < seg.end:
            return seg.label
    return None


def source_to_timeline(timeline, key="MIC_A.wav"):
    """Lähdeaika aikajanan ajaksi.

    Projektifixture alkaa lähteen sekunnista 1, synkkaklippi nollasta, joten
    puhejaksojen ajat on käännettävä ennen vertailua.
    """
    item = next(m for m in timeline.media if m.key == key)
    placement = item.placements[0]
    shift = float(placement.start - item.asset_start - placement.offset)
    return lambda t: t - shift


@needs_ffmpeg
@pytest.mark.parametrize("source", ["sync.fcpxml", "project.fcpxml"])
def test_speech_selects_the_right_camera(fixture_dir, source):
    timeline = read_fcpxml(str(fixture_dir / source))
    analysis = analyze(timeline)
    assert not analysis.errors
    tracks = _tracks()
    grid, start, end = build_grid(analysis, tracks, resolve_roles(timeline, tracks))
    decision = decide(
        grid, Globals(min_shot=1.5, lead=0.15, confirm=0.3, min_overlap=0.4)
    )
    to_timeline = source_to_timeline(timeline)

    # Yksinpuhelun keskellä pitää olla puhujan lähikuva.
    for spans, other, expected in (
        (SPEECH_A, SPEECH_B, "Host"),
        (SPEECH_B, SPEECH_A, "Guest"),
    ):
        for lo, hi in spans:
            mid = (lo + hi) / 2
            if any(o0 < mid < o1 for o0, o1 in other):
                continue  # päällekkäispuhe, oma sääntönsä
            at = to_timeline(mid)
            if not (float(start) + 1 < at < float(end) - 1):
                continue
            assert angle_at(decision.segments, at) == expected, f"kohta {mid}"


@needs_ffmpeg
def test_overlap_goes_wide(fixture_dir):
    """A puhuu 12–14 ja B 13,5–19: päällekkäisyys vie laajaan."""
    timeline = read_fcpxml(str(fixture_dir / "sync.fcpxml"))
    analysis = analyze(timeline)
    tracks = _tracks()
    grid, _, _ = build_grid(analysis, tracks, resolve_roles(timeline, tracks))
    decision = decide(
        grid,
        Globals(
            min_shot=1.5, lead=0.15, confirm=0.3, min_overlap=0.3, overlap_rule="wide"
        ),
    )
    at = source_to_timeline(timeline)(13.8)
    assert angle_at(decision.segments, at) == "Laaja"


def test_inferred_full_roster_shot_is_not_downgraded_to_context(fixture_dir):
    timeline = read_fcpxml(str(fixture_dir / "sync.fcpxml"))
    tracks = _tracks()
    tracks["WIDE.mp4"] = TrackConfig(role=ROLE_SHOT, covers=["Host", "Guest"])
    roles = resolve_roles(timeline, tracks)

    grid, _, _ = build_grid(Analysis(timeline=timeline), tracks, roles)

    assert grid.context_key == "WIDE.mp4"
    assert next(shot for shot in grid.shots if shot.key == "WIDE.mp4").context is False


@needs_ffmpeg
def test_envelope_cache_makes_the_second_pass_free(fixture_dir, monkeypatch):
    """Toinen ajo ei pura ääntä lainkaan.

    Ennen tämä mittasi seinäkelloa ja vaati alle 0,4 sekuntia. Se on
    nopeuden mittaus, ei välimuistin: kone jonka toinen ydin tekee jotain
    muuta kaataa sen vaikka välimuisti toimisi täydellisesti — niin kävi
    kesken käsittelyajon. Nyt purku kielletään, jolloin ohitus näkyy
    virheenä eikä hitautena.
    """
    from speechmix import rms as envelope

    timeline = read_fcpxml(str(fixture_dir / "sync.fcpxml"))
    analyze(timeline)  # lämmitys levylle

    def refuse(*args, **kwargs):
        raise AssertionError("verhokäyrä laskettiin uudestaan: välimuisti ohitettiin")

    monkeypatch.setattr(envelope, "_decode_rms", refuse)
    analyze(timeline)


@needs_ffmpeg
def test_server_round_trip(scratch_xml, monkeypatch):
    """Sama silmukka kuin käyttöliittymässä: säädä, katso, vie."""
    source = scratch_xml()
    state = AppState(xml_path=str(source))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    assert state.progress["ready"], "verhokäyrät eivät valmistuneet"

    client = TestClient(create_app(state))
    assert client.get("/").status_code == 200
    assert client.get("/api/state").json()["kind"] == "sync-clip"

    payload = {
        "tracks": {k: v.to_json() for k, v in _tracks().items()},
        "globals": Globals(
            min_shot=1.5, lead=0.15, confirm=0.3, min_overlap=0.4, project_name="Testi"
        ).to_json(),
    }
    result = client.post("/api/settings", json=payload).json()
    assert result["ok"], result.get("problems")
    assert len(result["segments"]) > 4
    assert result["preview"]["speakers"][0]["name"] == "Host"
    assert result["ms"] < 500

    exported = client.post("/api/export", json=payload).json()
    assert exported["ok"]
    written = ET.parse(exported["path"]).getroot()
    # Nimi kantaa myös sen mikä erottaa tämän viennin muista: Final Cut
    # näyttää projektin nimen eikä tiedostonimeä, joten ilman tätä peräkkäiset
    # tuonnit ovat selaimessa erottamattomia.
    shown = written.find(".//project").get("name")
    # Lähteen nimi ensin, sitten projektin nimi (ks. fcp_project_name).
    assert shown.startswith("sync · Testi")
    assert shown != "Testi", "vientiä ei voi erottaa muista Final Cutissa"
    assert len(written.find(".//spine")) == exported["cuts"]

    # Viennin polku on sovelluksen oma, joten sen voi näyttää ja avata; samaan
    # hakemistoon jäänyt vieras tiedosto ei ole.
    from autoraffkat.server import app as server_app

    opened = []

    class Done:
        returncode = 0
        stderr = ""

    monkeypatch.setattr(server_app.sys, "platform", "darwin")
    monkeypatch.setattr(server_app.subprocess, "run",
                        lambda cmd, **kw: opened.append(cmd) or Done())
    assert client.post("/api/reveal", json={"path": exported["path"]}).json() == {"ok": True}
    assert client.post("/api/final-cut", json={"path": exported["path"]}).json() == {"ok": True}
    assert len(opened) == 2
    stranger = pathlib.Path(exported["path"]).with_name("vieras.fcpxml")
    stranger.write_text("<x/>", encoding="utf-8")
    assert client.post("/api/reveal", json={"path": str(stranger)}).status_code == 403
    assert len(opened) == 2

    # Asetukset jäivät XML:n viereen seuraavaa jaksoa varten.
    assert source.with_suffix(".autoraffkat.json").exists()


def test_defaults_are_guessed_but_speakers_are_asked(scratch_xml):
    """Ensiavaus arvaa roolit nimistä; puhujat on silti nimettävä itse."""
    state = AppState(xml_path=str(scratch_xml()))
    state.load()
    assert state.settings.tracks["WIDE.mp4"].role == "wide"
    assert state.settings.tracks["MIC_A.wav"].role == "mic"

    client = TestClient(create_app(state))
    result = client.post("/api/settings", json={"tracks": {}, "globals": {}}).json()
    assert not result["ok"]
    assert any("puhujaa" in p or "speaker" in p.lower() for p in result["problems"])


def test_settings_api_accepts_shots_context_and_legacy_roles():
    """API tallentaa canonical-kuvat ja kääntää vanhat roolit kattavuudeksi."""
    state = AppState(xml_path="/tmp/settings.fcpxml")
    state.apply({"tracks": {
        "mic": {"role": "mic", "speaker": "Host"},
        "close": {"role": "close", "speaker": "Guest"},
        "group": {"role": "group", "covers": ["Host", "Guest"]},
        "wide": {"role": "wide"},
        "canonical": {"role": "shot", "covers": ["Host"], "context": True},
    }})
    tracks = state.settings.to_json()["tracks"]
    assert tracks["close"]["role"] == "shot"
    assert tracks["close"]["covers"] == ["Guest"]
    assert tracks["group"]["role"] == "shot"
    assert tracks["group"]["covers"] == ["Host", "Guest"]
    assert tracks["wide"]["role"] == "shot"
    assert set(tracks["wide"]["covers"]) == {"Host", "Guest"}
    assert tracks["wide"]["context"] is True
    assert tracks["canonical"]["role"] == "shot"
    assert tracks["canonical"]["covers"] == ["Host"]
    assert tracks["canonical"]["context"] is True
    assert tracks["mic"]["role"] == "mic"
    assert tracks["mic"]["speaker"] == "Host"


def test_crowd_seating_coverage_includes_all_context_and_multispeaker_shots():
    from types import SimpleNamespace

    from autoraffkat.analysis import Roles, ShotConfig

    state = AppState(xml_path="/tmp/seats.fcpxml")
    grid = SimpleNamespace(speakers=[SimpleNamespace(name="Host"),
                                     SimpleNamespace(name="Guest")])
    roles = Roles(shots=[
        ShotConfig("close", ["Host"]),
        ShotConfig("context", ["Host"], context=True),
        ShotConfig("two-shot", ["Host", "Guest"]),
        ShotConfig("wide", ["Host", "Guest"], context=True),
    ], wide_key="wide")
    _found, covered = state.crowd_seats(grid, roles)
    assert covered == {
        "context": [0], "two-shot": [0, 1], "wide": [0, 1],
    }


def test_new_tracks_are_guessed_even_when_the_episode_has_settings(scratch_xml):
    """Raita jota asetuksissa ei ole saa arvauksen, vaikka asetuksia on.

    Arvaus tehtiin vain jakson ensimmäisellä avauksella. Kun raita-avaimet
    muuttuivat — lukija oppi erottamaan tahdistetun kulman kameraksi ja
    mikiksi — tallennetut asetukset olivat vanhoilla avaimilla, ja jokainen
    uusi raita jäi käyttämättömäksi: mikit piti etsiä ja raahata käsin, eikä
    ryhmäkuvaan voinut valita ketään koska ketään ei ollut.
    """
    from autoraffkat import project
    from autoraffkat.project import ProjectSettings

    source = scratch_xml()
    project.save(str(source), ProjectSettings(
        tracks={"VANHA AVAIN": TrackConfig(role=ROLE_MIC, speaker="Vanha")}))
    state = AppState(xml_path=str(source))
    state.load()
    assert state.settings.tracks["MIC_A.wav"].role == ROLE_MIC
    assert state.settings.tracks["WIDE.mp4"].role == ROLE_WIDE
    # Tallennettu raita pysyy sellaisenaan.
    assert state.settings.tracks["VANHA AVAIN"].speaker == "Vanha"


def test_wide_can_be_excluded_and_exported(scratch_xml):
    """Laajan kuvan voi jättää käyttämättömäksi (unused), jolloin leikkaus käyttää vain lähikuvia."""
    state = AppState(xml_path=str(scratch_xml()))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    assert state.progress["ready"], "verhokäyrät eivät valmistuneet"

    client = TestClient(create_app(state))
    payload = {
        "tracks": {k: v.to_json() for k, v in _tracks().items()},
        "globals": Globals(min_shot=1.5, lead=0.15, confirm=0.3, min_overlap=0.4).to_json(),
    }
    payload["tracks"]["WIDE.mp4"]["role"] = "unused"
    result = client.post("/api/settings", json=payload).json()
    assert result["ok"], result.get("problems")
    assert result["segments"], "leikkauslista ei saa olla tyhjä"
    assert any(s["label"] == "Host" for s in result["segments"])
    assert any(s["label"] == "Guest" for s in result["segments"])
    # Ilman laajaa alku ja loppu ovat galleria: molemmat rinnakkain
    # (``gallery.py``, 2026-12-21). Kulma on silti oikea lähikuva.
    assert result["segments"][0]["gallery"] == ["Host", "Guest"]
    assert all(s["label"] in ("Host", "Guest") for s in result["segments"]
               if not s["gallery"])
    assert all(s["angle"] in ("CLOSE_A.mp4", "CLOSE_B.mp4") for s in result["segments"])

    # Viedään XML ja varmistetaan ettei laaja kuva päädy mukaan resursseihin tai spinelle
    exp = client.post("/api/export").json()
    assert exp["ok"], exp.get("problems")
    xml = pathlib.Path(exp["path"]).read_text(encoding="utf-8")
    root = ET.fromstring(xml)
    media_srcs = [rep.get("src", "") for rep in root.findall(".//media-rep")]
    assert any("CLOSE_A.mp4" in s for s in media_srcs)
    assert any("CLOSE_B.mp4" in s for s in media_srcs)
    assert not any("WIDE.mp4" in s for s in media_srcs)

    # Resolve-vienti: FCPXML 1.9, resurssien polku ``src``-attribuutissa
    res = client.post("/api/export", json={"dialect": "resolve"}).json()
    assert res["ok"], res.get("problems")
    rroot = ET.fromstring(pathlib.Path(res["path"]).read_text(encoding="utf-8"))
    assert rroot.get("version") == "1.9"
    assert "warnings" not in res or not any("monikamera" in w.lower() or "multicam" in w.lower() for w in res.get("warnings", []))
    assert not rroot.findall(".//media-rep")
    assert any("CLOSE_A.mp4" in a.get("src", "") for a in rroot.findall(".//asset"))
    assert client.post("/api/export", json={"dialect": "avid"}).status_code == 400
    # Valinta muistetaan projektille: tilassa ja tallennetussa asetuksessa
    assert client.get("/api/state").json()["export_dialect"] == "resolve"
    assert ProjectSettings.from_json(state.settings.to_json()).export_dialect == "resolve"
    client.post("/api/export", json={"dialect": "fcp"})
    assert client.get("/api/state").json()["export_dialect"] == "fcp"




@needs_ffmpeg
def test_a_group_shot_is_set_and_exported_through_the_interface(scratch_xml):
    """Kahden kuva roolitetaan rajapinnan kautta ja päätyy vientiin.

    Kummallakaan puhujalla ei ole omaa lähikuvaa, joten kaikki muu kuin
    laaja on kahden kuvaa — ei laajaa niin kuin ennen ryhmäkuvia.
    """
    state = AppState(xml_path=str(scratch_xml()))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    assert state.progress["ready"], "verhokäyrät eivät valmistuneet"

    client = TestClient(create_app(state))
    tracks = {k: v.to_json() for k, v in _tracks().items()}
    tracks["CLOSE_A.mp4"] = {"role": "group", "speaker": "",
                             "covers": ["Host", "Guest"]}
    tracks["CLOSE_B.mp4"] = {"role": "unused", "speaker": ""}
    result = client.post("/api/settings", json={
        "tracks": tracks,
        "globals": Globals(min_shot=1.5, lead=0.15, confirm=0.3,
                           min_overlap=0.4).to_json(),
    }).json()
    assert result["ok"], result.get("problems")
    shown = {(s["angle"], s["label"]) for s in result["segments"]}
    assert shown == {("WIDE.mp4", "Laaja"), ("CLOSE_A.mp4", "Host & Guest")}

    exp = client.post("/api/export").json()
    assert exp["ok"], exp.get("problems")
    root = ET.fromstring(pathlib.Path(exp["path"]).read_text(encoding="utf-8"))
    media_srcs = [rep.get("src", "") for rep in root.findall(".//media-rep")]
    assert any("CLOSE_A.mp4" in src for src in media_srcs)
    assert not any("CLOSE_B.mp4" in src for src in media_srcs)


@needs_ffmpeg
def test_vertical_export_evens_out_face_sizes(scratch_xml):
    """Pystyvienti zoomaa pienemmät kasvot suurimpien kokoisiksi.

    Käsin tehty pohja: Tomin kamera 1,22, jotta hänen kasvonsa olivat Mikon
    kokoiset. Taulukot annetaan suoraan, koska mittaus vaatii oikeat kasvot;
    tämä testaa että zoomi päätyy vientiin asti.
    """
    import numpy as np

    state = AppState(xml_path=str(scratch_xml()))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)

    def faces(h):
        n = 40
        return {"times": np.arange(n, dtype=np.float32), "found": np.ones(n, bool),
                "x": np.full(n, 0.45, np.float32), "w": np.full(n, 0.1, np.float32),
                "y": np.full(n, 0.4, np.float32), "h": np.full(n, h, np.float32)}

    # Taulukot annetaan suoraan. Pystykytkin käynnistäisi muuten mittauksen
    # (``video_missing``), ja sen valmistuminen korvaisi ne: macOSilla se
    # oli hitaampi kuin vienti, Windowsissa valmis ensin (CI 2026-10-13:
    # ``video_tables`` tyhjä, vienti ilman kehystystä).
    state.start_measure_video = lambda: None
    state.video_tables = {"CLOSE_A.mp4": faces(0.246), "CLOSE_B.mp4": faces(0.30)}
    client = TestClient(create_app(state))
    result = client.post("/api/settings", json={
        "tracks": {k: v.to_json() for k, v in _tracks().items()},
        "globals": Globals(min_shot=1.5, lead=0.15, confirm=0.3, min_overlap=0.4,
                           vertical=True).to_json(),
    }).json()
    assert result["ok"], result.get("problems")
    exp = client.post("/api/export").json()
    assert exp["ok"], exp.get("problems")
    root = ET.fromstring(pathlib.Path(exp["path"]).read_text(encoding="utf-8"))
    scales = {}
    for clip in root.findall(".//spine/*"):
        transform = clip.find("adjust-transform")
        name = clip.get("name", "")
        if transform is not None:
            scales.setdefault(name.split()[0], set()).add(
                round(float(transform.get("scale").split()[0]), 3))
    from autoraffkat.reframe import MAX_ZOOM

    assert scales.get("Host") == {round(min(0.30 / 0.246, MAX_ZOOM), 3)}, (
        scales, [m.key for m in state.timeline.media], list(state.video_tables),
        {k: (v.role, v.speaker) for k, v in state.settings.tracks.items()})
    assert scales.get("Guest") == {1.0}, scales


@needs_ffmpeg
@pytest.mark.parametrize("flip", [False, True], ids=["mitattu", "käsin"])
def test_vertical_follows_the_speaker_inside_a_two_shot(scratch_xml, flip):
    """Kahden kuva ilman lähikuvia: pystyrajaus seuraa puhujaa.

    Hostin ja Guestin kasvot mitataan kuvasta (tässä annettuina), kumpi on
    kumpi päätellään suun liikkeestä mikkien puheen aikana, ja vienti
    pilkkoo kahden kuvan puhujan mukaan ja rajaa kunkin palan hänen
    kasvoilleen. Host istuu vasemmalla: hänen palansa siirtyvät oikealle.
    """
    import numpy as np

    state = AppState(xml_path=str(scratch_xml()))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)

    def talking(spans, t):
        return any(a <= t < b for a, b in spans)

    rows = []
    for t in range(35):
        for x, spans in ((0.15, SPEECH_A), (0.65, SPEECH_B)):
            rows.append((t, x, 0.4 * talking(spans, t) * (t % 2)))
    n = len(rows)
    # Ks. edellä: mittauksen käynnistys korvaisi annetut taulukot.
    state.start_measure_video = lambda: None
    state.crowd_tables = {"CLOSE_A.mp4": {
        "times": np.arange(35, dtype=np.float32),
        "frame": np.array([r[0] for r in rows], np.int32),
        "x": np.array([r[1] for r in rows], np.float32),
        "w": np.full(n, 0.1, np.float32), "y": np.full(n, 0.4, np.float32),
        "h": np.full(n, 0.2, np.float32),
        "mouth": np.array([r[2] for r in rows], np.float32)}}

    tracks = {k: v.to_json() for k, v in _tracks().items()}
    tracks["CLOSE_A.mp4"] = {"role": "group", "speaker": "", "covers": ["Host", "Guest"]}
    tracks["CLOSE_B.mp4"] = {"role": "unused", "speaker": ""}
    client = TestClient(create_app(state))
    result = client.post("/api/settings", json={
        "tracks": tracks,
        "globals": Globals(min_shot=1.5, lead=0.15, confirm=0.3, min_overlap=0.4,
                           vertical=True).to_json(),
    }).json()
    assert result["ok"], result.get("problems")
    # Käyttöliittymä näkee mitä mitattiin, jotta väärän voi korjata.
    row = result["seats"]["CLOSE_A.mp4"][0]
    assert (row["part"], row["order"], row["manual"]) == ("CLOSE_A.mp4", ["Host", "Guest"], False)
    assert row["margin"] > 0
    # Kasvot nimettäviksi kuvassa: laatikko ja nimi kullekin, vasemmalta,
    # ja tiedoston hetki josta kuva haetaan.
    assert [f["name"] for f in row["faces"]] == ["Host", "Guest"]
    assert all(0 <= f["x"] < 1 and 0 < f["w"] <= 1 for f in row["faces"])
    assert row["media"] == "CLOSE_A.mp4" and row["at"] >= 0
    frame = client.get("/api/seats/frame", params={"media": row["media"], "at": row["at"]})
    assert frame.status_code == 200 and frame.headers["content-type"] == "image/jpeg"
    assert client.get("/api/seats/frame", params={"media": "nope", "at": 0}).status_code == 404
    if flip:
        tracks["CLOSE_A.mp4"]["seats"] = ["Guest", "Host"]
        result = client.post("/api/settings", json={
            "tracks": tracks,
            "globals": Globals(min_shot=1.5, lead=0.15, confirm=0.3, min_overlap=0.4,
                               vertical=True).to_json(),
        }).json()
        assert result["seats"]["CLOSE_A.mp4"][0]["order"] == ["Guest", "Host"]
        assert result["seats"]["CLOSE_A.mp4"][0]["manual"]
        # «Ei ihminen» ("-") jättää kasvon pois paikoista.
        tracks["CLOSE_A.mp4"]["seats"] = ["-", "Host"]
        result = client.post("/api/settings", json={
            "tracks": tracks,
            "globals": Globals(min_shot=1.5, lead=0.15, confirm=0.3, min_overlap=0.4,
                               vertical=True).to_json(),
        }).json()
        row = result["seats"]["CLOSE_A.mp4"][0]
        assert row["order"] == ["Host"] and [f["name"] for f in row["faces"]] == ["", "Host"]
        tracks["CLOSE_A.mp4"]["seats"] = ["Guest", "Host"]
        result = client.post("/api/settings", json={
            "tracks": tracks,
            "globals": Globals(min_shot=1.5, lead=0.15, confirm=0.3, min_overlap=0.4,
                               vertical=True).to_json(),
        }).json()
    exp = client.post("/api/export").json()
    assert exp["ok"], exp.get("problems")
    root = ET.fromstring(pathlib.Path(exp["path"]).read_text(encoding="utf-8"))
    moves = []
    for clip in root.find(".//sequence/spine"):
        transform = clip.find("adjust-transform")
        if transform is not None:
            start = float(Fraction(clip.get("offset").rstrip("s")))
            moves.append((start, float(transform.get("position").split()[0])))
    host = [x for t, x in moves if talking(SPEECH_A, t + 0.5) and not talking(SPEECH_B, t + 0.5)]
    guest = [x for t, x in moves if talking(SPEECH_B, t + 0.5) and not talking(SPEECH_A, t + 0.5)]
    assert host and guest, moves
    # Käsin käännetty järjestys voittaa mittauksen: Host rajataan oikealle.
    sign = -1 if flip else 1
    assert all(sign * x > 0 for x in host) and all(sign * x < 0 for x in guest), moves


@needs_ffmpeg
def test_shorts_style_punches_in_on_the_same_camera(scratch_xml, monkeypatch):
    """Shorts-tyyli rajapinnan kautta: vientiin tulee punch-inejä, eli
    saman kameran peräkkäisiä kuvia 112 %:ssa, ja nimeen «shorts».

    Fixturen «puhe» on yhtenäisiä siniääniä ilman lauseiden välisiä
    taukoja, joten painotuksia ei synny; niiden tunnistus on testattu
    ``test_movement``issa. Tässä pilkkoja lyö punchin ensimmäisen
    lähikuvan keskelle, ja testi katsoo että vienti kantaa sen perille.
    """
    from dataclasses import replace
    from itertools import pairwise

    from autoraffkat import movement

    def punch_middle(segments, grid):
        out, done = [], False
        for seg in segments:
            if not done and seg.label != "Laaja" and seg.end - seg.start >= 3 * 1.5:
                third = (seg.end - seg.start) / 3
                out += [replace(seg, end=seg.start + third),
                        replace(seg, start=seg.start + third, end=seg.end - third, punch=True),
                        replace(seg, start=seg.end - third)]
                done = True
            else:
                out.append(seg)
        return out

    monkeypatch.setattr(movement, "punch_segments", punch_middle)
    state = AppState(xml_path=str(scratch_xml()))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    client = TestClient(create_app(state))
    result = client.post("/api/settings", json={
        "tracks": {k: v.to_json() for k, v in _tracks().items()},
        "globals": {**Globals(min_shot=1.5, lead=0.15, confirm=0.3, min_overlap=0.4,
                              movement=True).to_json(),
                    "movement_style": "shorts", "wide_every": 0},
    }).json()
    assert result["ok"], result.get("problems")
    assert state.settings.globals.movement_style == "shorts"
    exp = client.post("/api/export").json()
    assert exp["ok"], exp.get("problems")
    assert "shorts" in pathlib.Path(exp["path"]).name
    root = ET.fromstring(pathlib.Path(exp["path"]).read_text(encoding="utf-8"))
    clips = list(root.find(".//sequence/spine"))
    punched = []
    for before, clip in pairwise(clips):
        transform = clip.find("adjust-transform")
        if transform is None or transform.get("scale") is None:
            continue
        if abs(float(transform.get("scale").split()[0]) - movement.PUNCH) < 1e-6:
            punched.append((before.get("ref"), clip.get("ref")))
    assert punched, "ei yhtään punch-iniä"
    assert all(a == b for a, b in punched), punched   # sama kamera ennen punchia


# ------------------------------------------------------------------ multicam


def _multicam_tracks():
    """Roolit raita-avaimilla: kulma on yksi raita, vaikka osia on kaksi."""
    return {
        "WIDE": TrackConfig(role=ROLE_WIDE),
        "CLOSE_A": TrackConfig(role=ROLE_CLOSE, speaker="Host"),
        "CLOSE_B": TrackConfig(role=ROLE_CLOSE, speaker="Guest"),
        "host Track1": TrackConfig(role=ROLE_MIC, speaker="Host"),
        "guest Track2": TrackConfig(role=ROLE_MIC, speaker="Guest"),
    }


@needs_ffmpeg
def test_a_mic_missing_from_one_part_does_not_end_the_programme(fixture_dir, tmp_path):
    """Osa B ilman vieraan mikkiä on silti osa ohjelmaa.

    Ohjelma rajattiin aikaan jossa *jokainen* mikki on olemassa, joten
    yhdestä osasta puuttuva mikki katkaisi ohjelman ensimmäisen osan
    loppuun: osa B putosi viennistä kokonaan, eikä mikään kertonut siitä.
    """
    import make_fixture

    path = tmp_path / "uneven.fcpxml"
    make_fixture.write_multicam_xml(
        str(path), make_fixture.make_parts(str(fixture_dir), {}),
        missing_in_b=("mic_b",))
    timeline = read_fcpxml(str(path))
    guest = next(t.key for t in timeline.tracks if "Track2" in t.key)
    assert timeline.track_span(guest) == (0, 18), "fixture: mikki vain osassa A"

    tracks = _multicam_tracks()
    tracks[guest] = tracks.pop("guest Track2")
    roles = resolve_roles(timeline, tracks)
    assert roles.problems == []
    grid, start, end = build_grid(analyze(timeline), tracks, roles)
    assert (float(start), float(end)) == (0.0, 36.0)
    decision = decide(
        grid, Globals(min_shot=1.5, lead=0.15, confirm=0.3, min_overlap=0.4))
    assert decision.segments[-1].end == pytest.approx(36.0)
    # Osassa B vieraan mikki on hiljaa, ei puhuja: kuva ei mene hänelle.
    assert not any(s.label == "Guest" and s.start >= 18.0 for s in decision.segments)


CAMS = ("wide", "close_a", "close_b")


@needs_ffmpeg
def test_a_third_mic_only_in_the_middle_part(fixture_dir, tmp_path, monkeypatch):
    """Kolme osaa: 3+2, 3+3, 3+2 — kolmas mikki vain keskimmäisessä.

    Oikea jakso tällä rakenteella: vieras on mukana vain keskellä. Ohjelma
    on koko aikajana, jokainen osa viittaa viennissä vain omiin
    kulmiinsa, ja käsittely tekee jokaisen mikkitiedoston.
    """
    import shutil

    import make_fixture

    # Omat kopiot lähteistä: käsittely kirjoittaa [mix]-tiedostot lähteen
    # viereen, ja jaetun fixturen vieressä ne näkyisivät muille testeille.
    for name in ("WIDE.mp4", "CLOSE_A.mp4", "CLOSE_B.mp4", "MIC_A.wav", "MIC_B.wav"):
        shutil.copy(fixture_dir / name, tmp_path / name)
    source = tmp_path / "parts.fcpxml"
    make_fixture.write_parts_xml(str(source), str(tmp_path), [
        (*CAMS, "mic_a", "mic_b"),
        (*CAMS, "mic_a", "mic_b", "mic_c"),
        (*CAMS, "mic_a", "mic_b"),
    ])
    timeline = read_fcpxml(str(source))
    key = {name: next(t.key for t in timeline.tracks if name in t.key)
           for name in ("Track1", "Track2", "Track3")}
    assert [len(timeline.track_media(key[n])) for n in key] == [3, 3, 1]
    assert timeline.track_span(key["Track3"]) == (12, 24)

    state = AppState(xml_path=str(source))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    assert state.progress["ready"], "verhokäyrät eivät valmistuneet"
    tracks = {
        "WIDE": TrackConfig(role=ROLE_WIDE),
        "CLOSE_A": TrackConfig(role=ROLE_CLOSE, speaker="Host"),
        "CLOSE_B": TrackConfig(role=ROLE_CLOSE, speaker="Guest"),
        key["Track1"]: TrackConfig(role=ROLE_MIC, speaker="Host"),
        key["Track2"]: TrackConfig(role=ROLE_MIC, speaker="Guest"),
        key["Track3"]: TrackConfig(role=ROLE_MIC, speaker="Third"),
    }
    client = TestClient(create_app(state))
    result = client.post("/api/settings", json={
        "tracks": {k: v.to_json() for k, v in tracks.items()},
        "globals": Globals(min_shot=1.5, lead=0.15, confirm=0.3,
                           min_overlap=0.4).to_json(),
    }).json()
    assert result["ok"], result.get("problems")
    assert (result["program"]["start"], result["program"]["end"]) == (0.0, 36.0)
    assert result["segments"][-1]["end"] == pytest.approx(36.0)

    exp = client.post("/api/export").json()
    assert exp["ok"], exp.get("problems")
    root = ET.fromstring(pathlib.Path(exp["path"]).read_text(encoding="utf-8"))
    clips = root.findall(".//spine/mc-clip")
    assert {c.get("ref") for c in clips} == {"m1", "m2", "m3"}
    for clip in clips:
        part = clip.get("ref")[1:]
        ids = {el.get("angleID") for el in clip.iter() if el.get("angleID")}
        assert all(i.startswith(f"P{part}") for i in ids), (part, ids)
        assert any("mic_c" in i for i in ids) == (part == "2"), (part, ids)

    # Käsittely: jokainen mikkitiedosto, eikä virheitä.
    import io
    import json

    from autoraffkat.audio import mix as mix_module
    from autoraffkat.audio import worker
    from autoraffkat.model import AudioSettings
    from autoraffkat.project import ProjectSettings

    monkeypatch.setattr(mix_module.chain, "load_pool", lambda *a, **k: None)
    settings = ProjectSettings(tracks=tracks, audio=AudioSettings(
        enabled=True, plugin_path="", debleed=True, duck=True))
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(
        {"xml_path": str(source), "settings": settings.to_json(), "force": True})))
    out = io.StringIO()
    monkeypatch.setattr("sys.stdout", out)
    assert worker.main() == 0
    done = None
    for line in out.getvalue().splitlines():
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if message.get("kind") == "done":
            done = message
    assert done is not None
    assert done["errors"] == {}
    assert len(done["replacements"]) == 7, sorted(done["replacements"])


@needs_ffmpeg
def test_a_synced_multicam_is_cut_processed_and_exported(fixture_dir, tmp_path, monkeypatch):
    """Kulmat synkkaklippeinä (kamera + mikki), vieras vain osassa 1.

    Rakenne on oikean projektin (hmh hannes): kamera ja mikki tahdistettu
    pareittain, pareista monikamera, kaksi osaa. Koko putki rajapinnan
    kautta: roolitus, leikkaus koko aikajanalle, käsittely ja vienti jossa
    jokainen mikki soi kerran.
    """
    import io
    import json
    import shutil

    import make_fixture

    from autoraffkat.audio import mix as mix_module
    from autoraffkat.audio import worker
    from autoraffkat.model import AudioSettings
    from autoraffkat.project import ProjectSettings

    for name in ("WIDE.mp4", "CLOSE_A.mp4", "CLOSE_B.mp4", "MIC_A.wav", "MIC_B.wav"):
        shutil.copy(fixture_dir / name, tmp_path / name)
    source = tmp_path / "synced.fcpxml"
    make_fixture.write_synced_multicam_xml(str(source), str(tmp_path))

    tracks = {
        "FOCUS CAM 1": TrackConfig(role=ROLE_CLOSE, speaker="Tomi"),
        "FOCUS CAM 2": TrackConfig(role=ROLE_WIDE),
        "FOCUS CAM 3": TrackConfig(role=ROLE_CLOSE, speaker="Mikko"),
        "Tomi": TrackConfig(role=ROLE_MIC, speaker="Tomi"),
        "Mikko": TrackConfig(role=ROLE_MIC, speaker="Mikko"),
        "Vieras": TrackConfig(role=ROLE_MIC, speaker="Vieras"),
    }
    monkeypatch.setattr(mix_module.chain, "load_pool", lambda *a, **k: None)
    settings = ProjectSettings(tracks=tracks, audio=AudioSettings(
        enabled=True, plugin_path="", debleed=True, duck=True))
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(
        {"xml_path": str(source), "settings": settings.to_json(), "force": True})))
    out = io.StringIO()
    monkeypatch.setattr("sys.stdout", out)
    assert worker.main() == 0
    monkeypatch.undo()
    done = [json.loads(line) for line in out.getvalue().splitlines()
            if line.startswith("{") and '"kind": "done"' in line][-1]
    assert done["errors"] == {}
    assert sorted(done["replacements"]) == [
        "Mikko_001.wav", "Mikko_002.wav", "Tomi_001.wav", "Tomi_002.wav",
        "Vieras_001.wav"]

    state = AppState(xml_path=str(source))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    assert state.progress["ready"], "verhokäyrät eivät valmistuneet"
    client = TestClient(create_app(state))
    result = client.post("/api/settings", json={
        "tracks": {k: v.to_json() for k, v in tracks.items()},
        "globals": Globals(min_shot=1.5, lead=0.15, confirm=0.3,
                           min_overlap=0.4).to_json(),
        "audio": settings.audio.to_json(),
    }).json()
    assert result["ok"], result.get("problems")
    assert (result["program"]["start"], result["program"]["end"]) == (0.0, 36.0)
    assert {s["angle"] for s in result["segments"]} >= {"FOCUS CAM 1", "FOCUS CAM 3"}

    exp = client.post("/api/export").json()
    assert exp["ok"], exp.get("problems")
    root = ET.fromstring(pathlib.Path(exp["path"]).read_text(encoding="utf-8"))
    mics = {"1": {"Tomi", "Vieras", "Mikko"}, "2": {"Tomi", "Mikko"}}
    for clip in root.findall(".//spine/mc-clip"):
        part = clip.get("ref")[-1]
        heard = [r.get("role").split(".")[1]
                 for source in clip.findall("mc-source")
                 if source.get("srcEnable") in ("all", "audio")
                 for r in source.findall("audio-role-source")
                 if r.get("active") != "0"]
        assert sorted(heard) == sorted(mics[part]), (part, heard)
    # Käsitelty ääni on vientiin ohjattu mikin assettiin, ei kameraan.
    from urllib.parse import unquote

    srcs = [unquote(rep.get("src", "")) for rep in root.iter("media-rep")]
    assert sum("[mix]" in s for s in srcs) == 5, srcs


@needs_ffmpeg
def test_multicam_speech_selects_the_right_camera(fixture_dir):
    """Sama tarkistus kuin synkkaklipille, mutta puhe jatkuu osien yli."""
    timeline = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    analysis = analyze(timeline)
    assert not analysis.errors
    tracks = _multicam_tracks()
    grid, start, end = build_grid(analysis, tracks, resolve_roles(timeline, tracks))
    # Ohjelma kattaa molemmat osat, ei vain jälkimmäistä.
    assert float(start) == 0.0 and float(end) > 30.0
    decision = decide(
        grid, Globals(min_shot=1.5, lead=0.15, confirm=0.3, min_overlap=0.4)
    )
    to_timeline = source_to_timeline(timeline, "host a Track1.wav")

    for spans, other, expected in (
        (SPEECH_A, SPEECH_B, "Host"),
        (SPEECH_B, SPEECH_A, "Guest"),
    ):
        for lo, hi in spans:
            mid = (lo + hi) / 2
            if any(o0 < mid < o1 for o0, o1 in other):
                continue
            at = to_timeline(mid)
            if not (float(start) + 1 < at < float(end) - 1):
                continue
            assert angle_at(decision.segments, at) == expected, f"kohta {mid}"


@needs_ffmpeg
def test_multicam_server_round_trip(scratch_xml):
    """Sama silmukka kuin käyttöliittymässä, monikameralähteellä."""
    source = scratch_xml("multicam.fcpxml")
    state = AppState(xml_path=str(source))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    client = TestClient(create_app(state))
    fetched = client.get("/api/state").json()
    assert fetched["kind"] == "multicam"
    assert fetched["parts"] == 2
    assert len(fetched["tracks"]) == 5
    assert all(len(t["parts"]) == 2 for t in fetched["tracks"])

    payload = {
        "tracks": {k: v.to_json() for k, v in _multicam_tracks().items()},
        "globals": Globals(
            min_shot=1.5,
            lead=0.15,
            confirm=0.3,
            min_overlap=0.4,
            project_name="Monikamera",
        ).to_json(),
    }
    result = client.post("/api/settings", json=payload).json()
    assert result["ok"], result.get("problems")
    assert len(result["segments"]) > 4

    exported = client.post("/api/export", json=payload).json()
    assert exported["ok"]
    written = ET.parse(exported["path"]).getroot()
    clips = written.findall(".//spine/mc-clip")
    assert clips, "vienti ei tuottanut monikameraklippejä"
    # Rajaylitykset pilkkoutuvat, joten klippejä on vähintään yhtä monta.
    assert len(clips) >= exported["cuts"]
    assert {c.get("ref") for c in clips} == {"mA", "mB"}


def test_multicam_wide_can_be_excluded(scratch_xml):
    """Monikamerasta voi jättää laajan kulman pois."""
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)

    client = TestClient(create_app(state))
    tracks = {k: v.to_json() for k, v in _multicam_tracks().items()}
    tracks["WIDE"]["role"] = "unused"
    payload = {
        "tracks": tracks,
        "globals": Globals(
            min_shot=1.5,
            lead=0.15,
            confirm=0.3,
            min_overlap=0.4,
            project_name="Monikamera",
        ).to_json(),
    }
    result = client.post("/api/settings", json=payload).json()
    assert result["ok"], result.get("problems")
    assert all(s["label"] in ("Host", "Guest") for s in result["segments"]
               if not s["gallery"])
    assert result["segments"][0]["gallery"] == ["Host", "Guest"]
    assert all(s["angle"] in ("CLOSE_A", "CLOSE_B") for s in result["segments"])

    exported = client.post("/api/export", json=payload).json()
    assert exported["ok"]
    written = ET.parse(exported["path"]).getroot()
    clips = written.findall(".//spine/mc-clip")
    assert clips
    # Varmistetaan että kaikki leikkaukset käyttävät vain lähikuvakulmia
    sources = [c.find("mc-source") for c in clips if c.find("mc-source") is not None]
    wide_angle_ids = set({t.key: t for t in state.timeline.tracks}["WIDE"].angle_ids)
    assert not any(s.get("angleID") in wide_angle_ids for s in sources)



def test_multicam_defaults_guess_speakers_from_mic_names(scratch_xml):
    """Mikin ensimmäinen sana on käytännössä aina puhujan nimi."""
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    assert state.settings.tracks["host Track1"].role == "mic"
    assert state.settings.tracks["host Track1"].speaker == "Host"
    assert state.settings.tracks["guest Track2"].speaker == "Guest"
    # Kameroita ei arvata: kulmat ovat 1, 2, 3 eikä niistä näe mitään.
    assert state.settings.tracks["CLOSE_A"].role == "unused"


def test_all_wide_is_a_problem_not_a_result(scratch_xml):
    """Ilman lähikuvia leikkaus olisi yhtä laajaa kuvaa — se on puute."""
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    client = TestClient(create_app(state))
    tracks = {k: v.to_json() for k, v in _multicam_tracks().items()}
    tracks["CLOSE_A"]["role"] = "unused"
    tracks["CLOSE_B"]["role"] = "unused"
    result = client.post("/api/settings", json={"tracks": tracks, "globals": {}}).json()
    assert not result["ok"]
    assert any("lähikuvaa" in p or "close-up" in p.lower() for p in result["problems"])


def test_roles_are_inherited_from_the_previous_episode(fixture_dir, tmp_path):
    """Kamera ei kerro kumpaa puhujaa se kuvaa, mutta viime jakso kertoo."""
    import shutil

    from autoraffkat import project

    previous = tmp_path / "jakso53.fcpxmld"
    previous.mkdir()
    project.save(
        str(previous / "Info.fcpxml"),
        project.ProjectSettings(
            tracks=dict(_multicam_tracks().items()),
            globals=Globals(min_shot=4.0),
        ),
    )

    current = tmp_path / "jakso54.fcpxmld"
    current.mkdir()
    shutil.copy(fixture_dir / "multicam.fcpxml", current / "Info.fcpxml")

    state = AppState(xml_path=str(current / "Info.fcpxml"))
    state.load()
    assert state.settings.tracks["CLOSE_A"].role == "shot"
    assert state.settings.tracks["CLOSE_A"].covers == ["Host"]
    assert state.settings.tracks["WIDE"].role == "shot"
    assert state.settings.tracks["WIDE"].covers == ["Host", "Guest"]
    assert state.settings.tracks["WIDE"].context is True
    assert state.settings.globals.min_shot == 4.0
    assert state.inherited_from.endswith("jakso53.autoraffkat.json")


def test_audio_settings_are_inherited_too(fixture_dir, tmp_path):
    """Kanavanauha ja vaimennus ovat samat viikosta toiseen."""
    import shutil

    from autoraffkat import project
    from autoraffkat.model import AudioSettings

    previous = tmp_path / "jakso53.fcpxmld"
    previous.mkdir()
    project.save(
        str(previous / "Info.fcpxml"),
        project.ProjectSettings(
            tracks=dict(_multicam_tracks().items()),
            audio=AudioSettings(
                enabled=True, duck=True, duck_db=-20.0, target_lufs=-17.0
            ),
        ),
    )

    current = tmp_path / "jakso54.fcpxmld"
    current.mkdir()
    shutil.copy(fixture_dir / "multicam.fcpxml", current / "Info.fcpxml")

    state = AppState(xml_path=str(current / "Info.fcpxml"))
    state.load()
    assert state.settings.audio.enabled and state.settings.audio.duck
    assert state.settings.audio.duck_db == -20.0
    assert state.settings.audio.target_lufs == -17.0


def test_own_settings_beat_the_previous_episode(fixture_dir, tmp_path):
    import shutil

    from autoraffkat import project

    other = tmp_path / "jakso53.fcpxmld"
    other.mkdir()
    project.save(
        str(other / "Info.fcpxml"),
        project.ProjectSettings(
            tracks={"WIDE": TrackConfig(role=ROLE_CLOSE, speaker="Väärin")}
        ),
    )

    current = tmp_path / "jakso54.fcpxmld"
    current.mkdir()
    xml = current / "Info.fcpxml"
    shutil.copy(fixture_dir / "multicam.fcpxml", xml)
    project.save(str(xml), project.ProjectSettings(tracks={
        "WIDE": TrackConfig(role=ROLE_WIDE),
        "MIC": TrackConfig(role=ROLE_MIC, speaker="Host"),
    }))

    state = AppState(xml_path=str(xml))
    state.load()
    assert state.settings.tracks["WIDE"].role == "shot"
    assert state.settings.tracks["WIDE"].covers == ["Host"]
    assert state.settings.tracks["WIDE"].context is True
    assert state.inherited_from == ""


def test_audio_settings_survive_a_round_trip(scratch_xml):
    """Ääniasetukset tallentuvat XML:n viereen kuten muutkin."""
    from autoraffkat import project

    source = scratch_xml("multicam.fcpxml")
    state = AppState(xml_path=str(source))
    state.load()
    client = TestClient(create_app(state))
    payload = {
        "tracks": {k: v.to_json() for k, v in _multicam_tracks().items()},
        "globals": {},
        "audio": {
            "enabled": True,
            "target_lufs": -18.0,
            "room_track": "WIDE",
            "room_db": -20.0,
        },
    }
    client.post("/api/settings", json=payload)
    saved = project.load(str(source)).audio
    assert saved.enabled and saved.target_lufs == -18.0
    assert saved.room_track == "WIDE" and saved.room_db == -20.0


def test_unknown_room_track_is_refused(scratch_xml):
    """Tuntematon raita jäisi hiljaa pois; se nollataan heti."""
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    client = TestClient(create_app(state))
    client.post(
        "/api/settings",
        json={
            "tracks": {},
            "globals": {},
            "audio": {"enabled": True, "room_track": "EI OLE"},
        },
    )
    assert state.settings.audio.room_track == ""


def test_plugin_parameters_belong_to_their_plugin(scratch_xml, tmp_path):
    """Säätimet nollataan kun liitännäinen vaihtuu.

    Toisen liitännäisen nimet eivät osu mihinkään — ja jos osuvat, ne osuvat
    väärään säätimeen. Se olisi huomaamaton virhe: käsittely menisi läpi ja
    kuulostaisi väärältä.
    """
    first = tmp_path / "Yksi.vst3"
    second = tmp_path / "Kaksi.vst3"
    first.mkdir()
    second.mkdir()
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    client = TestClient(create_app(state))

    def post(path, params):
        client.post(
            "/api/settings",
            json={
                "tracks": {},
                "globals": {},
                "audio": {"plugin_path": str(path), "plugin_params": params},
            },
        )

    post(first, {"input_gain": 3.0})
    assert state.settings.audio.plugin_params == {"input_gain": 3.0}
    post(second, {})
    assert state.settings.audio.plugin_params == {}
    assert state.settings.audio.plugin_path == str(second)


def test_plugin_parameters_accept_only_scalars(scratch_xml, tmp_path):
    """Arvot menevät ulkopuoliselle liitännäiselle, joten muu kuin luku,
    totuusarvo tai teksti ei pääse läpi."""
    fake = tmp_path / "Vale.vst3"
    fake.mkdir()
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    client = TestClient(create_app(state))
    client.post(
        "/api/settings",
        json={
            "tracks": {},
            "globals": {},
            "audio": {
                "plugin_path": str(fake),
                "plugin_params": {
                    "gain": 3,
                    "bypass": True,
                    "mode": "Voice",
                    "roska": [1, 2],
                    "tyhja": None,
                },
            },
        },
    )
    assert state.settings.audio.plugin_params == {
        "gain": 3.0,
        "bypass": True,
        "mode": "Voice",
    }


def test_plugin_parameters_endpoint_lists_the_controls(scratch_xml, monkeypatch):
    """Säätimet ovat oma pyyntönsä: liitännäisen lataus kestää sekunteja."""
    from speechmix import chain, editor

    monkeypatch.setattr(chain, "PLUGIN_DIRS", ("/x",))
    # Kyselyn tekee lapsiprosessi (editor.probe_specs), ei isäntäprosessi.
    monkeypatch.setattr(
        editor,
        "probe_specs",
        lambda path: ([{"name": "mix", "label": "Mix", "type": "float"}], 7),
    )
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    client = TestClient(create_app(state))
    data = client.get("/api/plugin-params", params={"path": "/x/Vale.vst3"}).json()
    assert data["total"] == 7 and data["params"][0]["name"] == "mix"


def test_plugin_parameters_endpoint_reports_a_missing_plugin(scratch_xml):
    """Virhe tulee heti eikä minuuttien päästä käsittelyn keskeltä.

    Viesti on käyttäjän kielellä, joten sitä ei verrata tekstinä: kieli on
    ContextVar eikä testin ajojärjestys saa ratkaista tulosta. Polku on siinä
    molemmilla kielillä, ja juuri se kertoo mikä meni pieleen.
    """
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    client = TestClient(create_app(state))
    response = client.get("/api/plugin-params", params={"path": "/ei/ole.vst3"})
    assert response.status_code == 400
    assert "/ei/ole.vst3" in response.json()["detail"]


def test_export_ignores_processed_audio_that_is_not_there(scratch_xml):
    """Puuttuvaan [mix]-tiedostoon ei viitata, vaikka se olisi kirjattu."""
    from autoraffkat.audio import mix as mixer

    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    state.mix_result = mixer.MixResult(
        replacements={"host a Track1.wav": "/ei/ole [mix].wav"}
    )
    state.settings.audio.enabled = True

    client = TestClient(create_app(state))
    payload = {
        "tracks": {k: v.to_json() for k, v in _multicam_tracks().items()},
        "globals": {},
        "audio": {"enabled": True},
    }
    result = client.post("/api/export", json=payload).json()
    assert result["ok"] and result["mixed"] == 0
    assert "%5Bmix%5D" not in ET.tostring(
        ET.parse(result["path"]).getroot(), encoding="unicode"
    )


def test_second_export_writes_a_new_file(scratch_xml):
    """Toinen vienti ei korvaa ensimmäistä.

    Edellinen leikkaus on tyypillisesti jo tuotu Final Cutiin ja sitä on
    ehditty muokata, eikä siihen työhön ole enää muuta lähdettä.
    """
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)

    client = TestClient(create_app(state))
    payload = {
        "tracks": {k: v.to_json() for k, v in _multicam_tracks().items()},
        "globals": {},
    }
    first = client.post("/api/export", json=payload).json()
    second = client.post("/api/export", json=payload).json()
    assert first["ok"] and second["ok"]
    assert first["path"] != second["path"]
    assert second["path"].endswith("-cut broadcast v2.fcpxml")
    assert os.path.exists(first["path"]) and os.path.exists(second["path"])
    # Ruudulla näkyvä polku kertoo mihin seuraava vienti menee.
    assert second["next_path"].endswith("-cut broadcast v3.fcpxml")
    assert client.get("/api/state").json()["output_path"] == second["next_path"]


def test_export_warns_when_audio_is_still_processing(scratch_xml):
    """Kesken käsittelyn vietäessä tulos on ehjä mutta käsittelemätön.

    Sitä ei huomaa Final Cutissa ennen kuin kuuntelee, ja silloin leikkaus on
    jo tehty — uusi vienti ei tuo tehtyjä muokkauksia mukanaan.
    """
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    state.settings.audio.enabled = True
    state.mix_progress["running"] = True

    client = TestClient(create_app(state))
    payload = {
        "tracks": {k: v.to_json() for k, v in _multicam_tracks().items()},
        "globals": {},
        "audio": {"enabled": True},
    }
    result = client.post("/api/export", json=payload).json()
    assert result["ok"] and result["mixed"] == 0
    assert any("kesken" in w or "running" in w.lower() for w in result["warnings"])


def test_export_is_quiet_when_audio_is_off(scratch_xml):
    """Ilman äänenkäsittelyä ei ole mitään varoitettavaa."""
    from autoraffkat.i18n import t

    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    client = TestClient(create_app(state))
    result = client.post(
        "/api/export",
        json={
            "tracks": {k: v.to_json() for k, v in _multicam_tracks().items()},
            "globals": {},
            "audio": {"enabled": False},
        },
    ).json()
    assert result["ok"] and result["warnings"] == []

    # Lähdetiedosto katoaa (irrotettu levy): vienti onnistuu mutta sanoo sen,
    # sillä muuten puuttuva kuva näkyy vasta Final Cutissa.
    gone = next(m for m in state.timeline.media if m.has_video)
    real = gone.path
    gone.path = real + ".gone"
    try:
        result = client.post("/api/export", json={}).json()
    finally:
        gone.path = real
    assert result["ok"]
    assert result["warnings"] == [
        t("export.source_missing", n=1, names=os.path.basename(real) + ".gone")]


def test_export_warns_when_the_source_has_no_multicam_clip(scratch_xml):
    """Littana vienti ei saa jäädä sanomatta.

    Lähde tehty «Synkronoi klipit»-komennolla (liitetyt lanet, ei
    monikameraa) tuottaa aina littanan viennin, mutta se ei saanut mitään
    varoitusta: käyttäjä huomasi vasta Final Cutissa, ettei kuvakulmaa voi
    vaihtaa, eikä syy näkynyt sinä.
    """
    from autoraffkat.i18n import t

    state = AppState(xml_path=str(scratch_xml("sync.fcpxml")))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    assert not state.timeline.multicams
    client = TestClient(create_app(state))
    result = client.post(
        "/api/export",
        json={"tracks": {k: v.to_json() for k, v in _tracks().items()}, "globals": {}},
    ).json()
    assert result["ok"], result.get("problems")
    assert t("export.flat_no_multicam") in result["warnings"]


def test_defaults_are_available_for_resetting(scratch_xml):
    """Säätimiä on kolmisenkymmentä ja ne periytyvät seuraavaan jaksoon.

    Ilman paluuta yhdestä huonosta arvosta ei pääsisi takaisin.
    """
    from autoraffkat.model import AudioSettings, Globals

    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    client = TestClient(create_app(state))
    data = client.get("/api/defaults").json()
    assert data["globals"] == Globals().to_json()
    assert data["audio"] == AudioSettings().to_json()
    assert data["audio"]["duck_db"] == -9.0


def test_changing_the_plugin_drops_its_saved_state(scratch_xml):
    """Tila on liitännäiskohtainen, joten se ei saa jäädä roikkumaan.

    Se on läpinäkymätön tavujono, jonka vain sen kirjoittanut liitännäinen
    osaa lukea. Toiselle liitännäiselle jätettynä se on parhaassa
    tapauksessa hyödytön ja pahimmassa se asettaa jotain — eikä kumpaakaan
    näkisi mistään.
    """
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    client = TestClient(create_app(state))
    state.settings.audio.plugin_path = "/oli/joskus.vst3"
    state.settings.audio.plugin_state = "dGlsYQ=="
    state.settings.audio.plugin_params = {"mix": 46.3}
    client.post(
        "/api/settings",
        json={"tracks": {}, "globals": {}, "audio": {"enabled": True, "plugin_path": ""}},
    )
    assert state.settings.audio.plugin_state == ""
    assert state.settings.audio.plugin_params == {}


def test_declick_sensitivity_round_trips(scratch_xml):
    """Naksujen herkkyys riippuu puhujasta, joten se on säädettävissä."""
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    client = TestClient(create_app(state))
    client.post(
        "/api/settings",
        json={
            "tracks": {},
            "globals": {},
            "audio": {"enabled": True, "declick": True, "declick_sensitivity": 0.8},
        },
    )
    assert state.settings.audio.declick_sensitivity == 0.8


def test_tracks_carry_kind_and_file_facts(scratch_xml):
    """Roolitus tarvitsee tiedon siitä mikä tiedosto on kyseessä."""
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    client = TestClient(create_app(state))
    tracks = {t["key"]: t for t in client.get("/api/state").json()["tracks"]}
    assert tracks["WIDE"]["kind"] == "video"
    assert tracks["host Track1"]["kind"] == "audio"
    # Kesto ja koko lasketaan yhteen kaikista osista.
    assert tracks["WIDE"]["total_duration"] > 0
    assert tracks["WIDE"]["total_size"] > 0


def test_index_versions_its_assets(scratch_xml):
    """Vanha tyyli uuden skriptin kanssa rikkoo asettelun huomaamatta."""
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    body = TestClient(create_app(state)).get("/").text
    assert "/static/app.js?v=" in body
    assert "/static/style.css?v=" in body


def test_server_messages_follow_the_language(scratch_xml):
    """Suomenkielinen banneri englanninkielisessä käyttöliittymässä on
    huonompi kuin ei käännöstä lainkaan."""
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    client = TestClient(create_app(state))

    client.post("/api/language", json={"language": "en"})
    result = client.post("/api/settings", json={"tracks": {}, "globals": {}}).json()
    assert not result["ok"]
    assert any("No speaker has a close-up" in p for p in result["problems"]), result[
        "problems"
    ]

    client.post("/api/language", json={"language": "fi"})
    result = client.post("/api/settings", json={"tracks": {}, "globals": {}}).json()
    assert any("Yhdelläkään puhujalla" in p for p in result["problems"]), result[
        "problems"
    ]


def test_language_is_remembered_and_inherited(fixture_dir, tmp_path):
    """Kieli valitaan kerran, ei joka jaksossa."""
    import shutil

    from autoraffkat import project

    previous = tmp_path / "jakso53.fcpxmld"
    previous.mkdir()
    settings = project.ProjectSettings(
        tracks=dict(_multicam_tracks().items())
    )
    settings.language = "en"
    project.save(str(previous / "Info.fcpxml"), settings)

    current = tmp_path / "jakso54.fcpxmld"
    current.mkdir()
    shutil.copy(fixture_dir / "multicam.fcpxml", current / "Info.fcpxml")
    state = AppState(xml_path=str(current / "Info.fcpxml"))
    state.load()
    assert state.language == "en"


def test_unknown_language_falls_back(scratch_xml):
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    client = TestClient(create_app(state))
    assert (
        client.post("/api/language", json={"language": "kl"}).json()["language"] == "fi"
    )


@needs_ffmpeg
def test_opening_another_xml_does_not_hang(scratch_xml):
    """«Avaa XML…» jumitti, eikä pyyntö palannut koskaan.

    Lukko otettiin kahdesti: reitti otti sen ja ``load()`` otti sen uudestaan,
    eikä ``threading.Lock`` ole rekursiivinen. Käyttöliittymässä se näkyi
    ikuisena «verhokäyrät 0/0» -tilana, koska ``load()`` nollaa edistymisen
    ennen kuin jää odottamaan lukkoa — eli vika näytti äänen laskennalta
    vaikka oli avauksessa.
    """
    first = scratch_xml("sync.fcpxml")
    second = scratch_xml("multicam.fcpxml")
    state = AppState(xml_path=str(first))
    state.load()
    client = TestClient(create_app(state))

    answer = {}

    def call():
        answer["data"] = client.post("/api/open", json={"path": str(second)}).json()

    worker = threading.Thread(target=call, daemon=True)
    worker.start()
    worker.join(timeout=30)
    assert not worker.is_alive(), "avaus jäi jumiin"
    assert answer["data"]["kind"] == "multicam"
    assert state.xml_path == str(second)


def test_export_name_and_note_follow_the_controls(scratch_xml):
    """Säätimet näkyvät sekä tiedostonimessä että viedyssä XML:ssä."""
    source = scratch_xml("multicam.fcpxml")
    state = AppState(xml_path=str(source))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    client = TestClient(create_app(state))

    payload = {
        "tracks": {k: v.to_json() for k, v in _multicam_tracks().items()},
        "globals": Globals(
            rhythm="hectic", min_shot=1.4, overlap_rule="louder"
        ).to_json(),
    }
    result = client.post("/api/settings", json=payload).json()
    assert result["ok"], result.get("problems")
    # Ruudulla näkyvä polku kertoo mitä vienti kirjoittaa.
    assert result["output_path"].endswith("-cut hectic louder.fcpxml")

    exported = client.post("/api/export", json=payload).json()
    assert exported["ok"]
    assert exported["path"].endswith("-cut hectic louder.fcpxml")
    assert exported["next_path"].endswith("-cut hectic louder v2.fcpxml")

    sequence = ET.parse(exported["path"]).getroot().find(".//sequence")
    assert [c.tag for c in sequence] == ["note", "spine", "metadata"]
    assert "1.4" in sequence.find("note").text
    md = {m.get("key"): m.get("value") for m in sequence.findall("metadata/md")}
    assert md["fi.autoraffkat.rhythm"] == "hectic"
    assert md["fi.autoraffkat.source"] == "multicam.fcpxml"


def test_rhythm_and_hang_reach_the_server(scratch_xml):
    """Säädin joka ei mene läpi jäisi nimeen ja metatietoon väärin.

    Rytmi ja häntä olivat käyttöliittymässä mutta puuttuivat vastaanotosta,
    joten tallennettu arvo pysyi oletuksena riippumatta siitä mitä ruudulla
    valittiin.
    """
    from autoraffkat import project

    source = scratch_xml("multicam.fcpxml")
    state = AppState(xml_path=str(source))
    state.load()
    client = TestClient(create_app(state))
    client.post(
        "/api/settings",
        json={
            "tracks": {},
            "globals": {"rhythm": "mellow", "hang": 1.0, "name_tags": False},
        },
    )
    saved = project.load(str(source)).globals
    assert saved.rhythm == "mellow"
    assert saved.hang == 1.0
    assert saved.name_tags is False
    # Tunnisteet pois: nimi on entisensä.
    assert project.next_output_path(
        str(source), project.name_tag(project.load(str(source)))
    ).endswith("-cut.fcpxml")


def test_reactions_on_without_measurements_warns_instead_of_silence(scratch_xml):
    """Asetus päällä ja lopputuloksessa ei mitään on tämän projektin vika.

    Reaktiokuvat tarvitsevat kuvan mittaukset, ja media voi olla irrotetulla
    levyllä. Vienti onnistuu silti — mutta ilman reaktiokuvia, ja sen on
    näyttävä, koska muuten käyttäjä luulee saaneensa ne.
    """
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    while not state.progress.get("ready"):
        time.sleep(0.05)
    state.settings.globals.reactions = True
    state.settings.tracks = _multicam_tracks()
    client = TestClient(create_app(state))
    exported = client.post("/api/export", json={}).json()
    # Ohitus olisi tässä pahempi kuin virhe: hiljaa ohittuva testi jättää
    # juuri tämän vikaluokan vartioimatta.
    assert exported.get("ok"), exported
    assert exported["reactions"] == 0
    assert any("mitattu" in w or "measured" in w for w in exported["warnings"]), \
        exported["warnings"]


def test_exported_reactions_are_placed_against_the_exported_cut(scratch_xml,
                                                                monkeypatch):
    """Reaktiokuvien sijoitusehdot tarkistetaan sitä leikkausta vasten joka viedään.

    Vienti leikkaa ``decide(..., marks=...)``:lla — mitatut reaktiohetket
    siirtävät katkaisukohtia. Sijoitus kutsui ``decide``:a uudestaan ilman
    niitä, ja ``fits`` tarkisti reaktion eri leikkausta vasten kuin se joka
    kirjoitettiin. Mitattuna pp 56:ssa: Wancken reaktio 25:31,0–25:33,2
    Nymanin kuvan päällä, mutta viedyssä leikkauksessa Wancken oma lähikuva
    alkoi 25:32 sen alla — eri kehystys, ja reaktion loppu näkyi hyppynä
    samassa kasvossa.
    """
    import numpy as np

    from autoraffkat import reactions as reactions_module
    from autoraffkat.server import app as app_module

    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    while not state.progress.get("ready"):
        time.sleep(0.05)
    state.settings.tracks = _multicam_tracks()
    state.settings.globals.reactions = True
    state.video_tables = {"stand-in": {}}

    marks = np.zeros((1, 1), dtype=bool)
    monkeypatch.setattr(AppState, "reaction_marks",
                        lambda self, grid, roles, program_start: marks)

    with_marks = []
    real_decide = app_module.decide

    def spy_decide(grid, g, marks=None, motion=None, angles=()):
        decision = real_decide(grid, g)
        if marks is not None:
            with_marks.append(decision)
        return decision

    placed_against = []

    def spy_find(*args, decision=None, **kwargs):
        placed_against.append(decision)
        return []

    monkeypatch.setattr(app_module, "decide", spy_decide)
    monkeypatch.setattr(reactions_module, "find", spy_find)

    client = TestClient(create_app(state))
    exported = client.post("/api/export", json={}).json()
    assert exported.get("ok"), exported
    assert placed_against, "export never placed reactions"
    assert all(any(d is m for m in with_marks) for d in placed_against), \
        "a reaction was placed against a cut the export does not write"


def test_measuring_video_returns_only_its_own_state(scratch_xml):
    """Mittausvastaus ei saa kantaa asetuksia mukanaan.

    Koko tilan palauttaminen houkutteli selainta sijoittamaan sen suoraan
    `state`:en, jolloin juuri liikutettu portti hyppäsi takaisin siihen
    mitä palvelimelle oli ehditty tallentaa. Kapea vastaus tekee siitä
    virheestä mahdottoman.
    """
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    while not state.progress.get("ready"):
        time.sleep(0.05)
    state.settings.tracks = _multicam_tracks()
    client = TestClient(create_app(state))
    body = client.post("/api/video").json()
    assert set(body) == {"video"}, body
    assert "globals" in client.get("/api/state").json()   # /api/state yhä laaja


def test_the_export_warns_when_reactions_are_visible_but_switched_off(scratch_xml):
    """Esikatselu näyttää reaktiokuvat myös kytkin pois — vienti ei kirjoita.

    Se on tahallista: näin näkee mitä päälle laittaminen toisi. Mutta
    silloin lupaus ja lopputulos eroavat, ja ero on kerrottava. Vienti
    ilman varoitusta jättäisi käyttäjän luulemaan saaneensa ne.
    """
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    while not state.progress.get("ready"):
        time.sleep(0.05)
    state.settings.tracks = _multicam_tracks()
    state.settings.globals.reactions = False
    client = TestClient(create_app(state))
    exported = client.post("/api/export", json={}).json()
    assert exported.get("ok"), exported
    # Kytkin pois: ei reaktioita eikä varoitusta niistä — varoitus kuuluu
    # vain silloin kun ne on pyydetty mutta ei saatu.
    assert exported["reactions"] == 0
    assert not any("reakti" in w.lower() or "reaction" in w.lower()
                   for w in exported["warnings"]), exported["warnings"]


def test_every_global_the_interface_shows_can_be_set(scratch_xml):
    """Vartio koko asetusluokalle, ei yhdelle kentälle.

    ``apply()`` poimii globaalit nimilistalta. Lista unohtui päivittää
    reaktiokuvia lisätessä, ja seuraus oli tämän projektin tyypillisin
    vika: rasti näkyi, liikkui, eikä koskaan päässyt palvelimelle. Joka
    tilan päivitys palautti sen pois ja vienti kirjoitti oikein nolla
    reaktiokuvaa — kaikki toimi paitsi se mitä käyttäjä pyysi.

    Tämä kokeilee jokaista ``Globals``in kenttää: jos kenttä ei mene läpi,
    se on joko lisättävä listalle tai kirjattava tähän syyn kanssa.
    """
    import dataclasses

    # Nämä eivät tule käyttöliittymästä vaan johdetaan muualta.
    NOT_FROM_UI = {
        "rhythm",            # oma esiasetusvalintansa
        "overlap_rule",      # oma valintansa, ei numero
        "long_take_rule",    # sama
        "project_name",      # oma kenttänsä
        "name_tags",         # oma rastinsa
        "reaction_detector",  # tunnistimen nimi, ei säädin
    }

    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    client = TestClient(create_app(state))
    missed = []
    for field in dataclasses.fields(Globals):
        if field.name in NOT_FROM_UI:
            continue
        current = getattr(state.settings.globals, field.name)
        if isinstance(current, bool):
            wanted = not current
        elif isinstance(current, (int, float)):
            wanted = round(float(current) + 0.25, 4) if current is not None else 0.25
        else:
            continue
        client.post("/api/settings", json={
            "tracks": {}, "globals": {field.name: wanted}, "audio": {}})
        if getattr(state.settings.globals, field.name) != wanted:
            missed.append(field.name)
    assert not missed, f"nämä eivät mene käyttöliittymästä läpi: {missed}"


@needs_ffmpeg
def test_opening_a_bundle_reads_the_xml_inside(scratch_xml, tmp_path):
    """«Avaa XML…» antaa ``.fcpxmld``-paketin polun, joka on hakemisto.

    Finderille paketti on tiedosto, joten sekä pywebview'n dialogi että
    Finderin oma valintaikkuna palauttavat paketin eivätkä sen sisältöä.
    Ilman ``pick.resolve``a avaus kaatui virheeseen «[Errno 21] Is a
    directory» eikä mitään latautunut — polku, jonka käyttäjä valitsi, on
    juuri se joka ei kelvannut.
    """
    first = scratch_xml("sync.fcpxml")
    inner = scratch_xml("multicam.fcpxml")
    bundle = tmp_path / "jakso.fcpxmld"
    bundle.mkdir()
    inner.rename(bundle / "Info.fcpxml")

    state = AppState(xml_path=str(first))
    state.load()
    client = TestClient(create_app(state))

    data = client.post("/api/open", json={"path": str(bundle)}).json()

    assert data["kind"] == "multicam"
    assert not state.load_error
    assert state.xml_path == str(bundle / "Info.fcpxml")


@needs_ffmpeg
def test_the_export_fades_the_programme_in_and_out(scratch_xml):
    """Ohjelma alkaa ja päättyy häivytykseen, ``FADE_FLOOR_DB``:stä ja siihen.

    Käyrä kirjoitetaan samoiksi ``<adjust-volume>``-keyframeiksi kuin
    vaimennuskin, joten tämä tarkistaa että pohja tosiaan päätyy tiedostoon:
    ``envelope_at`` palautti kuvan reunalla nollan, jolloin ensimmäinen ja
    viimeinen keyframe olivat 0 dB ja häivytys jäi tekemättä juuri niissä
    kahdessa kohdassa joita varten se on.
    """
    from speechmix.envelopes import FADE_FLOOR_DB

    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    while not state.progress.get("ready"):
        time.sleep(0.05)
    state.settings.tracks = _multicam_tracks()
    client = TestClient(create_app(state))

    exported = client.post("/api/export", json={}).json()
    assert exported.get("ok"), exported
    xml = pathlib.Path(exported["path"]).read_text(encoding="utf-8")

    floor = f'value="{FADE_FLOOR_DB:g}dB"'
    assert floor in xml, "häivytyksen pohjaa ei kirjoitettu lainkaan"
    # Yksi alkuun, yksi loppuun, jokaiselle mikkikulmalle.
    assert xml.count(floor) >= 2, xml.count(floor)


def test_vertical_export_without_measurements_warns(scratch_xml):
    """Pystyvienti päällä ja mitättömät kuvat: vienti syntyy letterboxilla,
    mutta hiljaa — «toimiva vienti joka ei tehnyt mitään» on tämän
    projektin toistuva vikaluokka ja se kerrotaan."""
    from autoraffkat.i18n import t

    source = scratch_xml("multicam.fcpxml")
    state = AppState(xml_path=str(source))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    client = TestClient(create_app(state))

    payload = {
        "tracks": {k: v.to_json() for k, v in _multicam_tracks().items()},
        "globals": Globals(rhythm="hectic", vertical=True).to_json(),
    }
    # Mittausnappi kytketään pois: taustasäie voisi muuten ehtiä täyttää
    # taulukot viennin välissä ja varoitus vaihtuisi ajasta riippuen.
    def _no_measurement(*a, **k):
        return None

    state.measure_video = _no_measurement
    client = TestClient(create_app(state))

    payload = {
        "tracks": {k: v.to_json() for k, v in _multicam_tracks().items()},
        "globals": Globals(rhythm="hectic", vertical=True).to_json(),
    }
    client.post("/api/settings", json=payload)
    exported = client.post("/api/export", json=payload).json()
    assert exported["ok"], exported.get("problems")
    assert t("export.vertical_unmeasured") in exported["warnings"]

    # Projekti on silti pysty: muoto ei ole mitä sattuu.
    sequence = ET.parse(exported["path"]).getroot().find(".//sequence")
    root = ET.parse(exported["path"]).getroot()
    fmt = next(f for f in root.iter("format")
               if f.get("id") == sequence.get("format"))
    assert fmt.get("height") == "1920"
    # Ja nimi kertoo variantin.
    assert exported["path"].endswith("vertical.fcpxml") or \
        "vertical" in exported["path"]


def _rendered(state, limit=300.0):
    """Odottaa renderöinnin loppuun ja sanoo jos se jäi kesken.

    Kahden minuutin silmukka loppui kerran hiljaa kesken renderöinnin
    (CI 2026-12-28, koko sarja 347 s, tavallisesti 170-247 s), ja virheeksi jäi
    puuttuva tiedosto. Raja on sama viisi minuuttia kuin test_camera_mics.py:ssä.
    """
    end = time.monotonic() + limit
    while state.render_progress.get("running"):
        assert time.monotonic() < end, f"renderöinti yhä kesken: {state.render_progress}"
        time.sleep(0.1)


def test_a_render_that_never_ends_is_named_and_not_a_missing_file():
    state = SimpleNamespace(render_progress={"running": True, "fraction": 0.4})
    with pytest.raises(AssertionError, match=r"yhä kesken.*0\.4"):
        _rendered(state, limit=0.2)


@needs_ffmpeg
def test_measuring_for_vertical_also_measures_the_crowd_shots(scratch_xml, monkeypatch):
    """Pystyvienti tarvitsee laajan ja ryhmäkuvien kaikki kasvot.

    Mittausnappi mittasi vain lähikuvat, joten laajaa ja kahden kuvaa ei
    voinut rajata puhujaan ilman erillistä pyyntöä — ja kun lähikuvat oli
    jo mitattu, automaattinen käynnistys ei käynnistynyt lainkaan.
    """
    from autoraffkat.video import analyse

    state = AppState(xml_path=str(scratch_xml()))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    for key, cfg in _tracks().items():
        state.settings.tracks[key] = cfg
    asked = []
    monkeypatch.setattr(analyse, "tables", lambda *a, **k: ({"CLOSE_A.mp4": {}}, {}))
    monkeypatch.setattr(analyse, "crowd_tables",
                        lambda roles, *a, **k: (asked.append(roles.wide_key)
                                                or {"WIDE.mp4": {"frame": []}}, {}))

    state.settings.globals.vertical = False
    state.measure_video()
    assert not asked and not state.crowd_tables

    state.settings.globals.vertical = True
    assert state.video_missing(), "lähikuvat mitattu, joukko ei: mittaus puuttuu"
    state.measure_video()
    assert asked == ["WIDE.mp4"] and "WIDE.mp4" in state.crowd_tables
    assert not state.video_missing()


@needs_ffmpeg
@pytest.mark.parametrize("layout", ["single", "wide_pair"])
def test_render_draws_the_same_cut_as_the_export(scratch_xml, layout):
    """«Renderöi video»: sama vienti, ja sen viereen MP4 joka näyttää sen.

    Kamerat ovat fixturessa eri värisiä (laaja harmaa, Host laivastonsininen,
    Guest viininpunainen), joten jokaisen kuvan keskiruudun väri kertoo
    näkyykö oikea kamera. Kesto on ohjelman ruutuina täsmälleen, ja Hostin
    puhe kuuluu siellä missä se aikajanalla on.
    """
    import subprocess

    import numpy as np

    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    client = TestClient(create_app(state))
    payload = {
        "tracks": {k: v.to_json() for k, v in _multicam_tracks().items()},
        "globals": Globals(min_shot=1.5, lead=0.15, confirm=0.3,
                           min_overlap=0.4, vertical=True, vertical_layout=layout).to_json(),
    }
    result = client.post("/api/settings", json=payload).json()
    assert result["ok"], result.get("problems")
    exp = client.post("/api/export", json={**payload, "render": True}).json()
    assert exp["ok"], exp.get("problems")
    movie = exp["render"]["path"]
    assert movie.endswith(".mp4") and movie[:-4] == exp["path"][:-7]
    _rendered(state)
    assert not state.render_progress.get("error"), state.render_progress
    assert pathlib.Path(movie).exists()

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
         "-show_entries", "stream=nb_read_frames,width,height", "-of", "csv=p=0", movie],
        check=True, capture_output=True, text=True).stdout.strip().split(",")
    width, height, frames = map(int, probe)
    assert (width, height) == (1080, 1920)
    program = result["program"]["duration"]
    assert frames == round(program * 25)

    colours = {"Laaja": (128, 128, 128), "Host": (0, 0, 128), "Guest": (128, 0, 0)}
    start = result["program"]["start"]
    for seg in result["segments"]:
        middle = (seg["start"] + seg["end"]) / 2 - start
        raw = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", f"{middle:.3f}", "-i", movie,
             "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            check=True, capture_output=True).stdout
        image = np.frombuffer(raw, np.uint8).reshape(1920, 1080, 3)
        pixel = image[960, 540]
        if layout == "wide_pair" and seg["label"] == "Laaja":
            # Pari: laaja kokonaisena ylhäällä (paneelin keskellä y = 304),
            # puhujan lähikuva alla, ei laajan siivua koko ruudulla.
            top = image[304, 540]
            assert np.abs(top.astype(int) - colours["Laaja"]).max() < 40, (seg, top)
            assert min(np.abs(pixel.astype(int) - colours[n]).max()
                       for n in ("Host", "Guest")) < 40, (seg, pixel)
            continue
        want = colours[seg["label"]]
        assert np.abs(pixel.astype(int) - want).max() < 40, (seg, pixel)

    pcm = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", movie, "-ac", "1", "-ar", "8000",
         "-f", "f32le", "-"], check=True, capture_output=True).stdout
    audio = np.frombuffer(pcm, np.float32)
    level = lambda a, b: 20 * np.log10(np.sqrt(np.mean(audio[int(a * 8000):int(b * 8000)] ** 2)) + 1e-9)  # noqa: E731
    talk_a, talk_b = SPEECH_A[0]
    assert level(talk_a - start + 0.5, talk_b - start - 0.5) > level(0.2 - start + 0.2, 0.8) + 20
    # Tahdissa ruudun tarkkuudella: puheen alku kuuluu siinä kohdassa missä
    # se aikajanalla on (±1 ruutu = 40 ms).
    frame = 0.005
    blocks = np.sqrt(np.mean(audio[: len(audio) // 40 * 40].reshape(-1, 40) ** 2, axis=1))
    onset = np.flatnonzero(blocks > 10 ** (-30 / 20))[0] * frame
    assert abs(onset - (talk_a - start)) < 0.04, onset


@needs_ffmpeg
@pytest.mark.parametrize("source", ["multicam.fcpxml", "sync.fcpxml"])
@pytest.mark.parametrize("vertical", [False, True])
def test_render_draws_the_gallery_with_everyone_in_their_panel(scratch_xml, vertical, source):
    """Ilman laajaa alku on galleria: Host vasemmalla (pystyssä ylhäällä) ja
    Guest oikealla (alhaalla), kumpikin oman kameransa värisenä
    (``gallery.py``, 2026-12-21)."""
    import subprocess

    import numpy as np

    state = AppState(xml_path=str(scratch_xml(source)))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    client = TestClient(create_app(state))
    flat = source == "sync.fcpxml"
    tracks = {k: v.to_json() for k, v in (_tracks() if flat else _multicam_tracks()).items()}
    tracks["WIDE.mp4" if flat else "WIDE"]["role"] = "unused"
    payload = {
        "tracks": tracks,
        "globals": Globals(min_shot=1.5, lead=0.15, confirm=0.3, min_overlap=0.4,
                           vertical=vertical).to_json(),
    }
    result = client.post("/api/settings", json=payload).json()
    assert result["ok"], result.get("problems")
    first = result["segments"][0]
    assert first["gallery"] == ["Host", "Guest"]
    exp = client.post("/api/export", json={**payload, "render": True}).json()
    assert exp["ok"], exp.get("problems")
    _rendered(state)
    assert not state.render_progress.get("error"), state.render_progress
    movie = exp["render"]["path"]
    w, h = (1080, 1920) if vertical else (1920, 1080)
    middle = (first["start"] + first["end"]) / 2 - result["program"]["start"]
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{middle:.3f}", "-i", movie,
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True).stdout
    image = np.frombuffer(raw, np.uint8).reshape(h, w, 3).astype(int)
    one, two = ((image[480, 540], image[1440, 540]) if vertical
                else (image[540, 480], image[540, 1440]))
    assert np.abs(one - (0, 0, 128)).max() < 40, one      # Host
    assert np.abs(two - (128, 0, 0)).max() < 40, two      # Guest


def _open(xml_path):
    state = AppState(xml_path=str(xml_path))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    return state, TestClient(create_app(state))


def _uses(xml_path, name):
    """Onko tiedosto viennin mediana (nimi on myös asetusten metatiedossa)."""
    return any((e.get("src") or "").endswith(name) for e in ET.parse(xml_path).iter())


def _still(path, size, color="0xC83214", look="null"):
    import subprocess

    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"color={color}:s={size},{look}", "-frames:v", "1", str(path)], check=True)
    return str(path)


@needs_ffmpeg
@pytest.mark.parametrize("source", ["multicam.fcpxml", "sync.fcpxml"])
@pytest.mark.parametrize("vertical", [False, True])
def test_the_gallery_sits_on_the_chosen_background(scratch_xml, tmp_path, vertical, source):
    """Taustakuva asetuksista vientiin ja videoon: oma kuva vaaka- ja
    pystyviennille, ihmiset pienempinä paneeleina sen päällä."""
    import subprocess

    import numpy as np

    from autoraffkat import layout

    state, client = _open(scratch_xml(source))
    flat = source == "sync.fcpxml"
    tracks = {k: v.to_json() for k, v in (_tracks() if flat else _multicam_tracks()).items()}
    tracks["WIDE.mp4" if flat else "WIDE"]["role"] = "unused"
    payload = {
        "tracks": tracks,
        "globals": Globals(min_shot=1.5, lead=0.15, confirm=0.3, min_overlap=0.4,
                           vertical=vertical).to_json(),
        "package": {"stage": {
            "path": _still(tmp_path / "vaaka.png", "1920x1080"),
            "vertical_path": _still(tmp_path / "pysty.png", "1080x1920", "0x14C832"),
            "title_room": False}},
    }
    result = client.post("/api/settings", json=payload).json()
    assert result["ok"], result.get("problems")
    assert client.get("/api/state").json()["package"]["stage"]["title_room"] is False
    exp = client.post("/api/export", json={**payload, "render": True}).json()
    assert exp["ok"], exp.get("problems")
    assert _uses(exp["path"], "pysty.png") is vertical
    assert _uses(exp["path"], "vaaka.png") is not vertical
    _rendered(state)
    assert not state.render_progress.get("error"), state.render_progress
    w, h = (1080, 1920) if vertical else (1920, 1080)
    first = result["segments"][0]
    middle = (first["start"] + first["end"]) / 2 - result["program"]["start"]
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{middle:.3f}", "-i", exp["render"]["path"],
         "-frames:v", "1", "-vf", "scale=in_color_matrix=bt709,format=rgb24",
         "-f", "rawvideo", "-"], check=True, capture_output=True).stdout
    image = np.frombuffer(raw, np.uint8).reshape(h, w, 3).astype(int)
    brand = (0x14, 0xC8, 0x32) if vertical else (0xC8, 0x32, 0x14)
    for y, x in ((10, 10), (h - 10, w - 10), (h // 2, w // 2)):
        assert np.abs(image[y, x] - brand).max() < 14, (y, x, image[y, x])
    host, guest = layout.stage_panels(2, w, h, False)
    for panel, color in ((host, (0, 0, 128)), (guest, (128, 0, 0))):
        x, y = (int(v) for v in panel.centre)
        assert np.abs(image[y, x] - color).max() < 40, image[y, x]


@needs_ffmpeg
def test_a_background_that_is_not_used_says_so(scratch_xml, tmp_path):
    """Asetus päällä ja tuloksessa ei mitään on kerrottava viennissä."""
    from autoraffkat.i18n import t

    _state, client = _open(scratch_xml("sync.fcpxml"))
    tracks = {k: v.to_json() for k, v in _tracks().items()}
    good = _still(tmp_path / "tausta.png", "1920x1080")
    clear = _still(tmp_path / "lasi.png", "640x360", "red@0.3", "format=rgba")

    def warnings(wide, vertical=False, **stage):
        tracks["WIDE.mp4"]["role"] = "wide" if wide else "unused"
        body = {"tracks": tracks, "package": {"stage": {
                    "path": "", "vertical_path": "", "title_room": True, **stage}},
                "globals": Globals(vertical=vertical).to_json()}
        done = client.post("/api/export", json=body).json()
        assert done["ok"], done
        return done["warnings"], any(
            _uses(done["path"], n) for n in ("tausta.png", "lasi.png"))

    found, written = warnings(False, path=good)
    assert written and not any("taustakuva" in w.lower() for w in found)
    found, written = warnings(True, path=good)
    assert t("export.stage_unused") in found and not written
    found, written = warnings(False, vertical=True, path=good)
    assert t("export.stage_shape") in found and not written
    found, written = warnings(False, path=str(tmp_path / "poissa.png"))
    assert t("export.stage_missing", name="poissa.png") in found and not written
    found, written = warnings(False, path=clear)
    assert t("export.stage_transparent", name="lasi.png") in found and not written
    found, written = warnings(False)
    assert not any("taustakuva" in w.lower() for w in found)


@needs_ffmpeg
def test_render_and_audio_processing_can_be_stopped(scratch_xml, monkeypatch):
    """Kummankin minuuttien työn saa pysäytettyä käyttöliittymästä.

    Renderöinti lopettaa ffmpegit eikä jätä tiedostoa; äänenkäsittelyn
    lapsiprosessi lopetetaan, ja valmiiksi ehtineet tiedostot jäävät
    käyttöön (``adopt``) kuten aina.
    """
    import sys
    import threading

    from autoraffkat import render

    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    client = TestClient(create_app(state))

    def slow(*args, stop=None, **kw):
        stop.wait(10)
        raise render.Stopped()

    monkeypatch.setattr(render, "render_program", slow)
    payload = {"tracks": {k: v.to_json() for k, v in _multicam_tracks().items()},
               "globals": Globals(min_shot=1.5, lead=0.15, confirm=0.3,
                                  min_overlap=0.4).to_json()}
    exp = client.post("/api/export", json={**payload, "render": True}).json()
    assert exp["ok"] and state.render_progress["running"]
    assert client.post("/api/render/stop").json()["ok"]
    for _ in range(100):
        if not state.render_progress["running"]:
            break
        time.sleep(0.05)
    assert state.render_progress["stopped"] and not state.render_progress["error"]

    monkeypatch.setattr(state, "_mix_command", lambda: [
        sys.executable, "-c", "import sys, time; sys.stdin.read(); time.sleep(30)"])
    worker = threading.Thread(target=state.run_mix)
    worker.start()
    for _ in range(100):
        if state._mix_child is not None:
            break
        time.sleep(0.05)
    assert client.post("/api/mix/stop").json()["ok"]
    worker.join(timeout=5)
    assert not worker.is_alive()
    assert not state.mix_progress["running"] and state.mix_progress["stopped"]


def _spine_files(root):
    """Viennin spinen leikkeiden tiedostot järjestyksessä."""
    names = {a.get("id"): a.get("name") for a in root.findall(".//asset")}
    return [names.get(c.get("ref"), c.get("ref")) for c in root.find(".//spine")
            if c.tag in ("video", "asset-clip")]


COVERAGES = {
    # Kaksi yksittäistä kuvaa kattaa Hostin; Guestilla on vain laaja.
    "two_singles_for_host": {
        "CLOSE_A.mp4": ["Host"], "CLOSE_B.mp4": ["Host"],
        "WIDE.mp4": ["Host", "Guest"],
    },
    # CLOSE_B kattaa molemmat: Host saa kaksi kuvaa, Guest yhden kahden kuvan.
    "host_in_two_guest_in_one": {
        "CLOSE_A.mp4": ["Host"], "CLOSE_B.mp4": ["Host", "Guest"],
        "WIDE.mp4": ["Host", "Guest"],
    },
    # Jokainen kuva kattaa jokaisen: valinta ei saa nojata puhujan nimeen.
    "everyone_in_every_shot": {
        "CLOSE_A.mp4": ["Host", "Guest"], "CLOSE_B.mp4": ["Host", "Guest"],
        "WIDE.mp4": ["Host", "Guest"],
    },
}


@needs_ffmpeg
@pytest.mark.parametrize("name", sorted(COVERAGES))
def test_the_export_follows_the_shots_the_preview_chose(scratch_xml, name):
    """Sama puhuja usemmassa kuvassa: vienti seuraa kuvan identiteettiä, ei nimeä.

    Eri kuvien nimike voi olla sama (``Host``), joten jos vienti ratkaisisi
    kuvan puhujan nimestä tai ``roles.closes``ista (yksi lähikuva per puhuja),
    se valitsisi väärän tai yhden kuvan kahdesti. Spinen tiedostojen järjestys
    on esikatselun kuvien järjestys, peräkkäiset samat yhdistettynä.
    """
    state = AppState(xml_path=str(scratch_xml()))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    assert state.progress["ready"], "verhokäyrät eivät valmistuneet"

    client = TestClient(create_app(state))
    tracks = {k: v.to_json() for k, v in _tracks().items()}
    for key, covers in COVERAGES[name].items():
        tracks[key] = {"role": "shot", "covers": covers,
                       "context": key == "WIDE.mp4"}
    result = client.post("/api/settings", json={
        "tracks": tracks,
        "globals": Globals(min_shot=1.5, lead=0.15, confirm=0.3,
                           min_overlap=0.4).to_json(),
    }).json()
    assert result["ok"], result.get("problems")
    chosen = [s["angle"] for s in result["segments"]]
    assert chosen, "leikkauslista ei saa olla tyhjä"

    exp = client.post("/api/export").json()
    assert exp["ok"], exp.get("problems")
    root = ET.fromstring(pathlib.Path(exp["path"]).read_text(encoding="utf-8"))
    merged = [a for i, a in enumerate(chosen) if i == 0 or chosen[i - 1] != a]
    assert _spine_files(root) == merged
    print(name, "kuvat:", sorted(set(chosen)))


MULTICAM_COVERAGES = {
    "two_singles_for_host": {
        "CLOSE_A": ["Host"], "CLOSE_B": ["Host"], "WIDE": ["Host", "Guest"],
    },
    "host_in_two_guest_in_one": {
        "CLOSE_A": ["Host"], "CLOSE_B": ["Host", "Guest"], "WIDE": ["Host", "Guest"],
    },
}


def _collapsed(keys):
    return [k for i, k in enumerate(keys) if i == 0 or keys[i - 1] != k]


@needs_ffmpeg
@pytest.mark.parametrize("name", sorted(MULTICAM_COVERAGES))
def test_the_multicam_export_follows_the_shots_the_preview_chose(scratch_xml, name):
    """Sama kuin litteällä lähteellä, mutta kulma on yksi raita useassa osassa.

    Viennin kuvakulma luetaan ``mc-source``n ``angleID``stä ja käännetään
    takaisin raidaksi; jakso kulkee osien rajojen yli, joten peräkkäiset samat
    kuvat yhdistetään ennen vertailua.
    """
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    assert state.progress["ready"], "verhokäyrät eivät valmistuneet"

    client = TestClient(create_app(state))
    tracks = {k: v.to_json() for k, v in _multicam_tracks().items()}
    for key, covers in MULTICAM_COVERAGES[name].items():
        tracks[key] = {"role": "shot", "covers": covers, "context": key == "WIDE"}
    result = client.post("/api/settings", json={
        "tracks": tracks,
        "globals": Globals(min_shot=1.5, lead=0.15, confirm=0.3,
                           min_overlap=0.4).to_json(),
    }).json()
    assert result["ok"], result.get("problems")
    chosen = _collapsed([s["angle"] for s in result["segments"]])
    assert chosen, "leikkauslista ei saa olla tyhjä"

    exp = client.post("/api/export").json()
    assert exp["ok"], exp.get("problems")
    root = ET.fromstring(pathlib.Path(exp["path"]).read_text(encoding="utf-8"))
    track_of = {angle: t.key for t in state.timeline.tracks for angle in t.angle_ids}
    shown = []
    for clip in root.findall(".//spine/mc-clip"):
        video = [s.get("angleID") for s in clip.findall("mc-source")
                 if s.get("srcEnable") in ("all", "video")]
        keys = {track_of.get(a) for a in video}
        # Kuvakulmia on yksi näytettävä; mikkikulmat ovat ``audio``-lähteitä.
        assert len(keys) == 1, (keys, video)
        shown.append(keys.pop())
    print(name, "kuvat:", sorted(set(shown)))
    assert _collapsed(shown) == chosen


@needs_ffmpeg
def test_program_in_out_range_reaches_xml_and_video_render(scratch_xml):
    """Rajaus toimii samalla kehysvälillä sekä XML-viennissä että renderissä."""
    from autoraffkat.program_range import resolve_range

    state = AppState(xml_path=str(scratch_xml("sync.fcpxml")))
    state.load()
    while not state.progress.get("ready"):
        time.sleep(0.05)
    state.settings.tracks = _tracks()
    full = state.compute()
    full_start, full_end = full["_grid"][1:3]
    frame = state.timeline.frame_duration
    requested_start = full_start + 10 * frame
    requested_end = full_end - 15 * frame
    expected = resolve_range(
        str(requested_start), str(requested_end), full_start, full_end, frame
    )
    jobs = []
    state.run_render = jobs.append
    client = TestClient(create_app(state))
    payload = {
        "tracks": {key: config.to_json() for key, config in _tracks().items()},
        "globals": state.settings.globals.to_json(),
        "program_range": {"start": float(requested_start), "end": float(requested_end)},
        "render": True,
    }

    exported = client.post("/api/export", json=payload).json()

    assert exported["ok"], exported
    assert jobs
    assert jobs[0]["program_start"] == float(expected[0])
    assert jobs[0]["frames"] == int((expected[1] - expected[0]) / frame)
    root = ET.parse(exported["path"]).getroot()
    sequence = root.find(".//sequence")
    assert sequence.get("duration") == f"{expected[1] - expected[0]}s"


def test_resolve_export_refuses_a_multicam_source(fixture_dir, tmp_path):
    """Monikameralähteen Resolve-vienti kieltäytyy selvästi eikä kirjoita vajaata XML:ää."""
    import shutil

    import make_fixture

    for name in ("WIDE.mp4", "CLOSE_A.mp4", "CLOSE_B.mp4", "MIC_A.wav", "MIC_B.wav"):
        if (fixture_dir / name).exists():
            shutil.copy(fixture_dir / name, tmp_path / name)
    source = tmp_path / "synced.fcpxml"
    make_fixture.write_synced_multicam_xml(str(source), str(tmp_path))
    state = AppState(xml_path=str(source))
    state.load()
    client = TestClient(create_app(state))
    res = client.post("/api/export", json={"dialect": "resolve"})
    assert res.status_code == 400
    from autoraffkat.i18n import t

    assert res.json()["detail"] == t("export.resolve_multicam")
    assert [p.name for p in tmp_path.glob("*.fcpxml")] == ["synced.fcpxml"]


def test_resolve_choice_is_saved_by_settings_without_export(scratch_xml):
    """Valinta tallentuu asetusten mukana, ei vasta viennissä."""
    state = AppState(xml_path=str(scratch_xml()))
    state.load()
    client = TestClient(create_app(state))
    from autoraffkat import project

    client.post("/api/settings", json={"dialect": "resolve"})
    # Luetaan levyltä, ei muistissa olevasta tilasta
    assert project.load(state.xml_path).export_dialect == "resolve"
    client.post("/api/settings", json={"tracks": {}})
    assert project.load(state.xml_path).export_dialect == "resolve"


def test_resolve_export_before_load_is_not_a_server_error(scratch_xml):
    client = TestClient(create_app(AppState(xml_path=str(scratch_xml()))))
    res = client.post("/api/export", json={"dialect": "resolve"})
    assert res.status_code < 500
