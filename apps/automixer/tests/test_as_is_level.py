"""Finished audio as a track: its clips keep their levels against each other, and the
whole track gets one gain that brings it to the speech.

The owner, 2026-12-28: "I would keep the relative loudness of the as-is clips within the
track, but then the entire track should be balanced with other speech tracks", and "if I
then turn the clip down, I wanted it to be kept down".
"""

from __future__ import annotations

import json

import numpy as np
import pyloudnorm as pyln
import pytest
import soundfile as sf
from test_stems_folder import RATE, _edit, _folder

from automixer import session, stem_folder, stems_mix
from speechmix import stems

NAME = "klipit MASTERED.wav"
#: Nobody speaks between 21.1 and 28 s, so the two clips are heard alone.
FIRST, SECOND = (22, 24), (25, 27)
#: The microphones' room noise in that stretch peaks at -57 dBFS (measured), 0.0014.
ROOM = 0.003
#: A 2 s clip measures 0.56 dB low inside a silent track: BS.1770 counts the 400 ms blocks
#: that are partly silence at its edges. It shrinks with length.
EDGES = 0.7


def _clip(lufs, seconds=2, crest=None):
    x = np.random.default_rng(5).normal(0, 0.05, (seconds * RATE, 2)).astype(np.float32)
    x *= np.float32(10 ** ((lufs - pyln.Meter(RATE).integrated_loudness(x)) / 20))
    if crest:
        x[RATE] = crest
    return x


def _add(folder, *clips, tell=True):
    """``clips``: (where, audio, gain in dB). The file has the gains, as kuulas exports."""
    out = np.zeros((40 * RATE, 2), dtype=np.float32)
    gains = []
    for (a, b), audio, gain in clips:
        out[a * RATE:b * RATE] = audio * np.float32(10 ** (gain / 20))
        gains.append({"start_frame": a * RATE, "frames": (b - a) * RATE, "gain_db": gain})
    sf.write(folder / NAME, out, RATE, subtype="FLOAT")
    entry = {"id": "tk", "name": "klipit", "kind": "mastered", "speaker": "", "channels": 2,
             "file": NAME, "audible": True, "gain_db": 0.0, "pan": 0.0}
    if tell:
        entry["clip_gains"] = gains
    _edit(folder, lambda d: d["tracks"].append(entry))
    return out


def _mix(folder, out, **options):
    stems_mix.mix_folder(str(folder), str(out), cache=False, **options)
    return sf.read(out, always_2d=True)[0]


def _lufs(audio, where):
    return pyln.Meter(RATE).integrated_loudness(audio[where[0] * RATE:where[1] * RATE])


def test_a_quiet_track_comes_to_the_speech_with_one_gain(tmp_path):
    folder = _folder(tmp_path, bed=False)
    source = _add(folder, (FIRST, _clip(-26), 0.0))
    mix = _mix(folder, tmp_path / "x.wav")
    assert _lufs(mix, FIRST) == pytest.approx(-16.0, abs=EDGES)
    heard, was = (x[22 * RATE:24 * RATE] for x in (mix, source))
    factor = float(np.sum(heard * was) / np.sum(was ** 2))
    assert np.abs(heard - factor * was).max() < ROOM, "something else than one gain"


def test_a_loud_track_comes_down_to_the_speech(tmp_path):
    folder = _folder(tmp_path, bed=False)
    _add(folder, (FIRST, _clip(-12), 0.0))
    assert _lufs(_mix(folder, tmp_path / "x.wav"), FIRST) == pytest.approx(-16.0, abs=EDGES)


def test_the_target_asked_for_is_the_speech_level(tmp_path):
    folder = _folder(tmp_path, bed=False)
    _add(folder, (FIRST, _clip(-26), 0.0))
    mix = _mix(folder, tmp_path / "x.wav", target_lufs=-19.0)
    assert _lufs(mix, FIRST) == pytest.approx(-19.0, abs=EDGES)


def test_a_clip_turned_down_stays_down(tmp_path):
    folder = _folder(tmp_path, bed=False)
    _add(folder, (FIRST, _clip(-20), 0.0), (SECOND, _clip(-20), -9.0))
    mix = _mix(folder, tmp_path / "x.wav")
    assert _lufs(mix, FIRST) == pytest.approx(-16.0, abs=EDGES)
    assert _lufs(mix, SECOND) == pytest.approx(-25.0, abs=EDGES)


def test_the_only_clip_turned_down_stays_down(tmp_path):
    folder = _folder(tmp_path, bed=False)
    _add(folder, (FIRST, _clip(-16), -9.0))
    assert _lufs(_mix(folder, tmp_path / "x.wav"), FIRST) == pytest.approx(-25.0, abs=EDGES)


def test_clips_of_different_levels_keep_the_difference(tmp_path):
    folder = _folder(tmp_path, bed=False)
    _add(folder, (FIRST, _clip(-20), 0.0), (SECOND, _clip(-26), 0.0))
    mix = _mix(folder, tmp_path / "x.wav")
    assert _lufs(mix, FIRST) - _lufs(mix, SECOND) == pytest.approx(6.0, abs=0.2)


def test_peaks_hold_the_gain_back_and_it_is_said(tmp_path, capsys):
    folder = _folder(tmp_path, bed=False)
    source = _add(folder, (FIRST, _clip(-26, crest=0.6), 0.0))
    mix = _mix(folder, tmp_path / "x.wav")
    level = _lufs(mix, FIRST)
    assert -24.5 < level < -18.0
    heard, was = (x[22 * RATE:24 * RATE] for x in (mix, source))
    factor = float(np.sum(heard * was) / np.sum(was ** 2))
    assert np.abs(heard - factor * was).max() < ROOM, "the limiter touched it"
    assert "peaks" in capsys.readouterr().out


def test_a_folder_that_does_not_say_the_clip_gains_is_mixed_as_before(tmp_path, capsys):
    """An older kuulas: a clip turned down cannot be told from a quiet one."""
    folder = _folder(tmp_path, bed=False)
    _add(folder, (FIRST, _clip(-26), 0.0), tell=False)
    assert _lufs(_mix(folder, tmp_path / "x.wav"), FIRST) == pytest.approx(-26.0, abs=EDGES)
    assert "clip_gains" in capsys.readouterr().out


@pytest.mark.parametrize("gains", [
    {}, ["x"], [{"start_frame": 0, "frames": 10}],
    [{"start_frame": -1, "frames": 10, "gain_db": 0}],
    [{"start_frame": 0, "frames": 10, "gain_db": float("nan")}],
    [{"start_frame": 0, "frames": 10, "gain_db": True}]])
def test_clip_gains_that_make_no_sense_are_refused(tmp_path, gains):
    folder = _folder(tmp_path)
    _add(folder, (FIRST, _clip(-20), 0.0))
    listing = json.loads((folder / "tracks.json").read_text("utf-8"))
    listing["tracks"][-1]["clip_gains"] = gains
    (folder / "tracks.json").write_text(json.dumps(listing), encoding="utf-8")
    with pytest.raises(stems.StemError, match="clip_gains"):
        stem_folder.load(folder)


def test_a_session_keeps_the_clip_gain_and_tells_it(tmp_path):
    """It was dropped: a finished clip turned down in Hindenburg played at full level."""
    sf.write(tmp_path / "k.wav", _clip(-16, seconds=6), RATE, subtype="FLOAT")
    path = tmp_path / "k.nhsx"
    path.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<Session Samplerate="48000">
  <AudioPool Path="" Location="{tmp_path}"><File Id="1" Name="k.wav" Channels="2"/></AudioPool>
  <Tracks><Track Name="klipit mastered" Volume="-4">
    <Region Ref="1" Start="01.000" Length="06.000" Offset="00.000"/>
    <Region Ref="1" Start="10.000" Length="06.000" Offset="00.000" ClipGain="-9"/>
  </Track></Tracks>
</Session>""", encoding="utf-8")
    (track,) = session.load(path, tmp_path / "work").tracks
    audio = sf.read(track["path"])[0]
    assert _lufs(audio, (1, 7)) - _lufs(audio, (10, 16)) == pytest.approx(9.0, abs=0.1)
    assert _lufs(audio, (1, 7)) == pytest.approx(-16.0, abs=0.2), "the fader is not applied"
    assert [round(g, 3) for _, _, g in track["clip_gains"]] == [0.0, -9.0]


@pytest.mark.parametrize(("tell", "said"), [(True, False), (False, True)])
def test_the_fader_is_not_called_unapplied_when_it_is_in_the_file(tmp_path, tell, said):
    """kuulas, 2026-12-28: its stems for automixer have the fader in them, and clip_gains
    says so. The note claimed that it was not applied."""
    folder = _folder(tmp_path)
    _add(folder, (FIRST, _clip(-20), -3.0), tell=tell)
    _edit(folder, lambda d: d["tracks"][-1].update(gain_db=-3.0))
    assert any("klipit: gain_db" in note for note in stem_folder.load(folder).notes) is said
