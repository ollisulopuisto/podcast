"""Kameran ääni ohjelmaraitana, kun ulkoisia mikkejä ei ole (vaihe 1, 2026-12-19).

Ilman mikkejä vienti riisui kameroilta äänen eikä tuonut tilalle mitään:
leikkaus oli äänetön. Nyt valitun kameran (oletuksena laaja) ääni on oma
ohjelmaraitansa: käsittely ajaa sen ketjun läpi yhtenä raitana, ja vienti
liittää sen leikkauksen alle — käsiteltynä jos sellainen on, muuten raakana.

Käsitelty WAV ei peri kameran aikakoodia: kameran asset alkaa aikakoodistaan
(pp 61: 1506921/25 s), mutta WAV alkaa nollasta, ja sama virhe kuin kameroissa
toistuisi («Invalid edit with no respective media»).
"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from xml.etree import ElementTree as ET

from autoraffkat.analysis import resolve_roles
from autoraffkat.audio import mix
from autoraffkat.finalcut.read import read_fcpxml
from autoraffkat.finalcut.write import _lane_source_time, _room_asset
from autoraffkat.model import ROLE_MIC, ROLE_SHOT, AudioSettings, TrackConfig


def _cams_only(fixture_dir, wide=True):
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    cams = [t for t in tl.tracks if t.has_video]
    for item in tl.media:
        if item.has_video:
            item.has_audio = True
    tracks = {cams[0].key: TrackConfig(role=ROLE_SHOT, covers=["Host"], context=wide)}
    for t in cams[1:]:
        tracks[t.key] = TrackConfig(role=ROLE_SHOT, covers=["Guest"])
    return tl, tracks, cams


def test_auto_takes_the_wide_shot_when_there_are_no_mics(fixture_dir):
    tl, tracks, cams = _cams_only(fixture_dir)
    roles = resolve_roles(tl, tracks)
    assert mix.programme_track(tl, roles, AudioSettings()) == cams[0].key


def test_external_mics_win_and_off_means_off(fixture_dir):
    tl, tracks, _ = _cams_only(fixture_dir)
    assert mix.programme_track(tl, resolve_roles(tl, tracks),
                               AudioSettings(camera_audio="off")) == ""
    mic = next(t for t in tl.tracks if not t.has_video)
    tracks[mic.key] = TrackConfig(role=ROLE_MIC, speaker="Host")
    assert mix.programme_track(tl, resolve_roles(tl, tracks), AudioSettings()) == ""


def test_a_chosen_camera_is_used(fixture_dir):
    tl, tracks, cams = _cams_only(fixture_dir)
    roles = resolve_roles(tl, tracks)
    chosen = AudioSettings(camera_audio=cams[1].key)
    assert mix.programme_track(tl, roles, chosen) == cams[1].key
    # Raita jota ei ole tai jossa ei ole ääntä ei kelpaa: takaisin automaattiin.
    assert mix.programme_track(tl, roles, AudioSettings(camera_audio="nope")) == cams[0].key


def test_the_programme_is_one_job_that_lands_in_its_own_basket(fixture_dir):
    tl, tracks, cams = _cams_only(fixture_dir)
    roles = resolve_roles(tl, tracks)
    jobs = mix._jobs(tl, roles, AudioSettings(enabled=True))
    assert jobs and all(job["programme"] for job in jobs)
    assert {job["key"] for job in jobs} == {m.key for m in tl.track_media(cams[0].key)}
    assert all(job["target"].endswith(" [mix].wav") and job["speaker"] == "" for job in jobs)
    result = mix.MixResult()
    mix._record(result, jobs[0])
    # Ei korvaa kameraa: kuva viittaa yhä kameratiedostoon.
    assert not result.replacements
    assert result.programme == [(jobs[0]["key"], jobs[0]["target"])]


def test_the_export_gets_the_raw_camera_audio_without_processing(fixture_dir, tmp_path):
    tl, tracks, cams = _cams_only(fixture_dir)
    roles = resolve_roles(tl, tracks)
    off = AudioSettings(enabled=False)
    entries = mix.programme_entries(tl, roles, off, mix.MixResult())
    keys = {m.key for m in tl.track_media(cams[0].key)}
    assert {k for k, _, _ in entries} == keys
    assert all(path == "" and role == mix.PROGRAMME_ROLE for _, path, role in entries)
    # Käsitelty ja olemassa oleva tiedosto voittaa raa'an.
    done = tmp_path / "wide [mix].wav"
    done.write_bytes(b"x")
    key = next(iter(keys))
    result = mix.MixResult(programme=[(key, str(done))])
    on = mix.programme_entries(tl, roles, AudioSettings(enabled=True), result)
    assert (key, str(done), mix.PROGRAMME_ROLE) in on
    assert mix.programme_entries(tl, roles, AudioSettings(camera_audio="off"), result) == []


def test_a_processed_wav_does_not_inherit_the_camera_timecode():
    from fcpxml.model import MediaItem, Placement

    tc = Fraction(1506921, 25)
    cam = MediaItem(key="cam", name="CAM", path="/v/cam.mp4", src="", asset_start=tc,
                    asset_duration=Fraction(5976), has_video=True, has_audio=True,
                    placements=[Placement(offset=Fraction(0), start=tc,
                                          duration=Fraction(5976))])
    p = cam.placements[0]
    # Raaka kameran ääni: aikakoodin aikapohja, kuten kuvallakin.
    assert _lane_source_time(cam, p, Fraction(10), processed=False) == tc + 10
    # Käsitelty WAV: tiedoston oma aika.
    assert _lane_source_time(cam, p, Fraction(10), processed=True) == 10
    source = ET.Element("asset", {"name": "CAM", "start": "1506921/25s",
                                  "duration": "5976s", "audioRate": "48000"})
    asset = _room_asset(source, "r9", "/v/cam [mix].wav")
    assert asset.get("start") == "0s"
    raw = _room_asset(source, "r9", "")
    assert raw.get("start") == "1506921/25s"


def test_settings_accept_the_camera_choice():
    s = AudioSettings(camera_audio="off")
    assert replace(s, camera_audio="auto").camera_audio == "auto"
    assert AudioSettings().camera_audio == "auto"


def test_a_cameras_only_export_carries_the_programme_lane(fixture_dir, validate_fcpxml):
    """Monikameravienti ilman mikkejä: laajan kuvan oma ääni ohjelmaraitana,
    kameran tiedostosta ja aikapohjasta, omalla lanellaan (ennen: äänetön).

    Koko polku API:n kautta odottaisi minuutteja kestävää huulimittausta
    (puhe luetaan kuvasta), joten vienti kirjoitetaan tässä suoraan samoilla
    merkinnöillä joita ``programme_entries`` antaa."""
    from autoraffkat.finalcut.write import build_multicam_fcpxml
    from autoraffkat.model import Segment

    tl, tracks, _cams = _cams_only(fixture_dir)
    roles = resolve_roles(tl, tracks)
    entries = mix.programme_entries(tl, roles, AudioSettings(enabled=False), mix.MixResult())
    xml = build_multicam_fcpxml(
        tl, [Segment("CLOSE_A", "Host", 0.0, 18.0), Segment("CLOSE_B", "Guest", 18.0, 36.0)],
        [], Fraction(0), Fraction(36), "Kameran ääni", room=entries)
    root = ET.fromstring(xml)
    lanes = [c for c in root.iter("asset-clip") if c.get("audioRole") == mix.PROGRAMME_ROLE]
    assert lanes and {c.get("lane") for c in lanes} == {"-1"}
    assets = {a.get("id"): a for a in root.iter("asset")}
    asset = assets[lanes[0].get("ref")]
    assert asset.get("hasVideo") is None and asset.get("hasAudio") == "1"
    assert "WIDE" in asset.find("media-rep").get("src")
    validate_fcpxml(xml, "programme.fcpxml")
