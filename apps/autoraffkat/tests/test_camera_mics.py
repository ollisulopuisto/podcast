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
