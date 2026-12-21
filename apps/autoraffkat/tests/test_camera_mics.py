"""Kameran ääni puhujan mikkinä, kun erillisiä mikkejä ei ole (vaihe 2, 2026-12-21).

Etätallenteessa jokaisella on oma tiedostonsa: yksi kasvo ja yksi ääni. Ilman
tätä ääni oli vain ohjelmaraita (vaihe 1), ja puhuja luettiin huulista. Nyt
lähikuvan oma ääni on sen puhujan mikki: puhujan tunnistus, käsittely ja
vienti toimivat kuten erillisillä mikeillä.
"""

from __future__ import annotations

from xml.etree import ElementTree as ET

import pytest
from conftest import needs_ffmpeg
from make_fixture import SPEECH_A, SPEECH_B

from autoraffkat.analysis import analyze, build_grid, resolve_roles
from autoraffkat.audio import mix
from autoraffkat.decide import decide
from autoraffkat.finalcut.read import read_fcpxml
from autoraffkat.model import (
    ROLE_CLOSE,
    ROLE_MIC,
    ROLE_SHOT,
    ROLE_WIDE,
    AudioSettings,
    Globals,
    TrackConfig,
)


def _remote(fixture_dir):
    tl = read_fcpxml(str(fixture_dir / "remote.fcpxml"))
    keys = [t.key for t in tl.tracks]
    tracks = {keys[0]: TrackConfig(role=ROLE_CLOSE, speaker="Host"),
              keys[1]: TrackConfig(role=ROLE_CLOSE, speaker="Guest")}
    return tl, tracks, keys


def test_each_close_up_is_its_speakers_mic(fixture_dir):
    tl, tracks, keys = _remote(fixture_dir)
    roles = resolve_roles(tl, tracks)
    assert roles.mics == {"Host": [keys[0]], "Guest": [keys[1]]}
    assert roles.visual_speakers == []
    assert roles.problems == []
    # Mikit ovat nyt olemassa, joten ohjelmaraitaa (vaihe 1) ei tehdä.
    assert mix.programme_track(tl, roles, AudioSettings()) == ""


def test_off_and_a_chosen_camera_keep_the_old_behaviour(fixture_dir):
    tl, tracks, keys = _remote(fixture_dir)
    off = resolve_roles(tl, tracks, camera_audio="off")
    assert off.mics == {} and off.visual_speakers == ["Host", "Guest"]
    chosen = resolve_roles(tl, tracks, camera_audio=keys[0])
    assert chosen.mics == {}


def test_a_wide_means_one_room_so_auto_keeps_the_programme_track(fixture_dir):
    """Samassa huoneessa jokainen kamera kuulee kaikki: lähikuvan ääni ei ole
    puhujan mikki. Laaja kertoo että ollaan samassa huoneessa."""
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    for item in tl.media:
        item.has_audio = True
    cams = [t for t in tl.tracks if t.has_video]
    tracks = {cams[0].key: TrackConfig(role=ROLE_WIDE),
              cams[1].key: TrackConfig(role=ROLE_CLOSE, speaker="Host"),
              cams[2].key: TrackConfig(role=ROLE_CLOSE, speaker="Guest")}
    assert resolve_roles(tl, tracks).mics == {}
    forced = resolve_roles(tl, tracks, camera_audio="mics")
    assert forced.mics == {"Host": [cams[1].key], "Guest": [cams[2].key]}


def test_separate_mics_win(fixture_dir):
    tl = read_fcpxml(str(fixture_dir / "sync.fcpxml"))
    for item in tl.media:
        item.has_audio = True
    tracks = {"CLOSE_A.mp4": TrackConfig(role=ROLE_CLOSE, speaker="Host"),
              "CLOSE_B.mp4": TrackConfig(role=ROLE_CLOSE, speaker="Guest"),
              "MIC_A.wav": TrackConfig(role=ROLE_MIC, speaker="Host")}
    roles = resolve_roles(tl, tracks, camera_audio="mics")
    assert roles.mics == {"Host": ["MIC_A.wav"]}
    assert roles.visual_speakers == ["Guest"]


def test_a_silent_close_up_is_still_read_from_the_picture(fixture_dir):
    tl = read_fcpxml(str(fixture_dir / "sync.fcpxml"))
    tracks = {"CLOSE_A.mp4": TrackConfig(role=ROLE_CLOSE, speaker="Host"),
              "CLOSE_B.mp4": TrackConfig(role=ROLE_CLOSE, speaker="Guest")}
    roles = resolve_roles(tl, tracks)
    assert roles.mics == {}
    assert roles.visual_speakers == ["Host", "Guest"]


@needs_ffmpeg
def test_speech_in_each_file_picks_its_own_close_up(fixture_dir):
    """Toisen ääni vuotaa −20 dB: oma puhe voittaa silti."""
    tl, tracks, _ = _remote(fixture_dir)
    analysis = analyze(tl)
    assert not analysis.errors
    grid, start, end = build_grid(analysis, tracks, resolve_roles(tl, tracks))
    decision = decide(grid, Globals(min_shot=1.5, lead=0.15, confirm=0.3, min_overlap=0.4))
    checked = 0
    for spans, other, expected in ((SPEECH_A, SPEECH_B, "Host"),
                                   (SPEECH_B, SPEECH_A, "Guest")):
        for lo, hi in spans:
            mid = (lo + hi) / 2
            if any(o0 < mid < o1 for o0, o1 in other):
                continue
            if not (float(start) + 1 < mid < float(end) - 1):
                continue
            seg = next(s for s in decision.segments if s.start <= mid < s.end)
            # Galleria (ei laajaa) on kontekstikuva; yksinpuhelussa lähikuva.
            if seg.gallery:
                continue
            assert seg.label == expected, f"kohta {mid}"
            checked += 1
    assert checked >= 3


@pytest.mark.parametrize("processed", [False, True])
def test_the_export_takes_the_picture_and_the_mic_from_the_same_file_apart(
        fixture_dir, processed, tmp_path, validate_fcpxml):
    """Kuva spinelle ilman ääntä, ääni lanelle ilman kuvaa, puhujan roolilla.

    Yhteinen assetti ei käy: käsitelty WAV ohjaisi kuvankin itseensä, ja
    lanen kuva näkyisi gallerian paneelien takaa."""
    from fractions import Fraction

    from autoraffkat.finalcut.write import build_fcpxml
    from autoraffkat.model import Segment

    tl, tracks, keys = _remote(fixture_dir)
    roles = resolve_roles(tl, tracks)
    mic_tracks = [(key, name) for name, ks in roles.mics.items() for key in ks]
    done = {k: str(tmp_path / f"{k}.mix.wav") for k in keys} if processed else {}
    segments = [Segment(keys[0], "Host", 0.0, 18.0), Segment(keys[1], "Guest", 18.0, 36.0)]
    xml = build_fcpxml({m.key: m for m in tl.media}, segments, mic_tracks,
                       tl.frame_duration, Fraction(0), Fraction(36), "Etä",
                       replacements=done)
    root = ET.fromstring(xml)
    assets = {a.get("id"): a for a in root.iter("asset")}
    spine = root.find(".//spine")
    for clip in spine:
        asset = assets[clip.get("ref")]
        assert asset.get("hasAudio") is None, "kuvan assetti soisi"
        assert asset.find("media-rep").get("src").endswith(".mp4")
    lanes = [c for c in root.iter("asset-clip") if c.get("lane", "0").startswith("-")]
    heard = [c for c in lanes if c.get("enabled") != "0"]
    assert sorted(c.get("audioRole") for c in heard) == ["dialogue.Guest", "dialogue.Host"]
    for clip in heard:
        asset = assets[clip.get("ref")]
        assert asset.get("hasVideo") is None, "lanen kuva näkyisi paneelien takaa"
        src = asset.find("media-rep").get("src")
        assert src.endswith(".mix.wav" if processed else ".mp4")
        if processed:
            # WAV alkaa nollasta: lanen alku tiedoston ajassa.
            assert clip.get("start") == "0s"
    # Raaka kaksonen käsitellylle, pois päältä, kameran omasta tiedostosta.
    twins = [c for c in lanes if c.get("enabled") == "0"]
    assert len(twins) == (2 if processed else 0)
    for clip in twins:
        asset = assets[clip.get("ref")]
        assert asset.get("hasVideo") is None
        assert asset.find("media-rep").get("src").endswith(".mp4")
    validate_fcpxml(xml, "remote.fcpxml")


@needs_ffmpeg
def test_a_remote_episode_is_cut_and_exported_through_the_interface(scratch_xml):
    """Kaksi kuva+ääni-tiedostoa API:n läpi: ei huulimittausta odotettavana,
    puhe luetaan tiedostojen omasta äänestä ja vienti soittaa ne puhujien
    rooleilla. "mics" säilyy asetuksena, tuntematon arvo palaa "auto"ksi."""
    import time

    from fastapi.testclient import TestClient

    from autoraffkat.server.app import AppState, create_app

    state = AppState(xml_path=str(scratch_xml("remote.fcpxml")))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    assert state.progress["ready"]
    keys = [t.key for t in state.timeline.tracks]
    client = TestClient(create_app(state))
    payload = {
        "tracks": {keys[0]: TrackConfig(role=ROLE_CLOSE, speaker="Host").to_json(),
                   keys[1]: TrackConfig(role=ROLE_CLOSE, speaker="Guest").to_json()},
        "globals": Globals(min_shot=1.5, lead=0.15, confirm=0.3,
                           min_overlap=0.4).to_json(),
        "audio": {"camera_audio": "mics"},
    }
    result = client.post("/api/settings", json=payload).json()
    assert result["ok"], result.get("problems")
    assert state.settings.audio.camera_audio == "mics"
    assert result["speech"]["missing"] == []
    exported = client.post("/api/export", json=payload).json()
    assert exported["ok"]
    root = ET.parse(exported["path"]).getroot()
    heard = {c.get("audioRole") for c in root.iter("asset-clip")
             if c.get("lane", "0").startswith("-") and c.get("enabled") != "0"}
    assert {"dialogue.Host", "dialogue.Guest"} <= heard

    payload["audio"] = {"camera_audio": "nonsense"}
    client.post("/api/settings", json=payload)
    assert state.settings.audio.camera_audio == "auto"


def test_camera_words_are_not_suggested_as_speakers():
    from autoraffkat.server.app import speaker_from_name

    assert speaker_from_name("zencastr-video-olli_1", video=True) == "Olli"
    assert speaker_from_name("Camera 1", video=True) == ""
    assert speaker_from_name("IMG_1234", video=True) == ""


@pytest.fixture(scope="module")
def three_remote(tmp_path_factory):
    """Kolme etävideota eri kokoisina ja eri nopeuksilla, kukin vuorollaan
    äänessä (0-8, 8-16, 16-24 s ja uudestaan), muut vuotavat -20 dB."""
    import subprocess

    folder = tmp_path_factory.mktemp("etä")
    shapes = {"olli": ("1920x1080", 25), "maija": ("1280x720", 30), "pekka": ("1280x720", 25)}
    paths = []
    for own, (name, (size, fps)) in enumerate(shapes.items()):
        voices = []
        for who in range(3):
            level = 0.3 if who == own else 0.03
            voices.append(f"{level}*sin(2*PI*{220 + 110 * who}*t)*eq(mod(floor(t/8),3),{who})")
        path = folder / f"{name}.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=navy:s={size}:r={fps}",
             "-f", "lavfi", "-i", f"aevalsrc='{'+'.join(voices)}+0.002*random(0)':s=48000",
             "-t", "48", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)],
            check=True)
        paths.append(str(path))
    return paths


@needs_ffmpeg
def test_three_video_files_become_an_episode(three_remote):
    """Tuo media -> nimet tiedostoista -> leikkaus -> vienti, ilman mikkiä,
    laajaa tai synkan arviota."""
    import time

    from fastapi.testclient import TestClient

    from autoraffkat.server.app import AppState, create_app

    state = AppState(xml_path="")
    client = TestClient(create_app(state))
    seen = client.post("/api/media/inspect", json={"paths": three_remote}).json()
    names = [s["speaker"] for s in seen["sources"]]
    assert names == ["Olli", "Maija", "Pekka"]
    made = client.post("/api/media/import", json={"paths": three_remote, "shifts": {}}).json()
    assert client.post("/api/open", json={"path": made["path"]}).status_code == 200
    for _ in range(400):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    assert state.progress["ready"]
    by_path = {state.timeline.track_media(t.key)[0].path: t.key for t in state.timeline.tracks}
    payload = {
        "tracks": {by_path[p]: TrackConfig(role=ROLE_SHOT, covers=[n]).to_json()
                   for p, n in zip(three_remote, names, strict=True)},
        "globals": Globals().to_json(),
    }
    result = client.post("/api/settings", json=payload).json()
    assert result["ok"], result.get("problems")
    segments = result["segments"]
    assert len(segments[0]["gallery"]) == 3, "alku on kaikki rinnakkain"
    for at, name in ((12, "Maija"), (20, "Pekka"), (28, "Olli"), (36, "Maija")):
        seg = next(s for s in segments if s["start"] <= at < s["end"])
        assert seg["label"] == name or name in seg["gallery"], (at, seg)
    assert {s["label"] for s in segments if not s["gallery"]} == set(names)
    exported = client.post("/api/export", json=payload).json()
    assert exported["ok"]
    root = ET.parse(exported["path"]).getroot()
    heard = {c.get("audioRole") for c in root.iter("asset-clip")
             if c.get("lane", "0").startswith("-") and c.get("enabled") != "0"}
    assert heard == {f"dialogue.{n}" for n in names}


@needs_ffmpeg
def test_three_video_files_are_processed_and_rendered(three_remote, tmp_path):
    """Äänenkäsittely videotiedostojen omasta äänestä ja MP4 sen päälle:
    jokainen saa oman käsitellyn mikin, vuoto vaimenee, ja kuvassa on
    päätöksen mukainen sisältö."""
    import json
    import shutil
    import subprocess
    import time

    import numpy as np
    from fastapi.testclient import TestClient

    from autoraffkat import media_import
    from autoraffkat.server.app import AppState, create_app

    paths = [shutil.copy(p, tmp_path) for p in three_remote]
    state = AppState(xml_path=media_import.write_source_project(paths, {}))
    state.load()
    for _ in range(400):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    names = ["Olli", "Maija", "Pekka"]
    by_path = {state.timeline.track_media(t.key)[0].path: t.key for t in state.timeline.tracks}
    payload = {
        "tracks": {by_path[p]: TrackConfig(role=ROLE_SHOT, covers=[n]).to_json()
                   for p, n in zip(paths, names, strict=True)},
        "globals": Globals().to_json(),
    }
    client = TestClient(create_app(state))
    assert client.post("/api/settings", json=payload).json()["ok"]
    assert client.post("/api/mix", json={}).json()["ok"]
    for _ in range(3000):
        if state.mix_progress and not state.mix_progress.get("running"):
            break
        time.sleep(0.1)
    assert not state.mix_progress.get("error"), state.mix_progress

    exported = client.post("/api/export", json={**payload, "render": True}).json()
    assert exported["ok"], exported
    assert exported["mixed"] == 3, exported["warnings"]
    for _ in range(3000):
        if not state.render_progress.get("running"):
            break
        time.sleep(0.1)
    assert not state.render_progress.get("error"), state.render_progress
    movie = exported["render"]["path"]
    info = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", movie],
        check=True, capture_output=True).stdout)["streams"]
    video = next(s for s in info if s["codec_type"] == "video")
    assert (video["width"], video["height"]) == (1920, 1080)

    def sound(path):
        raw = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "8000",
             "-f", "f32le", "-"], check=True, capture_output=True).stdout
        return np.frombuffer(raw, np.float32)

    def level(audio, a, b):
        return 20 * np.log10(np.sqrt(np.mean(audio[a * 8000:b * 8000] ** 2)) + 1e-9)

    # Jokainen vuoro kuuluu ohjelmassa samalla tasolla.
    programme = sound(movie)
    turns = [level(programme, a + 2, a + 6) for a in (0, 8, 16, 24, 32)]
    assert min(turns) > -35 and max(turns) - min(turns) < 6, turns
    # Oman mikin vuoto (toisen puhuessa) on lähteen -20 dB:tä hiljempaa.
    olli = sound(next(tmp_path.glob("olli*.wav")))
    assert level(olli, 26, 30) - level(olli, 10, 14) > 20
