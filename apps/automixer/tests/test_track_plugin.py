"""Tracks tagged with the same plug-in become one bus, and it runs once on them.

The owner, 2026-12-28: "if two tracks get tagged with apply earshot to them, then you
make them into a bus". The plug-in runs before the levelling, as it does on one track,
and from there on the bus is one voice.
"""

from __future__ import annotations

import argparse
import sys

import numpy as np
import pyloudnorm as pyln
import pytest
import soundfile as sf
from test_speech_bus import _db, plugin  # noqa: F401 - the fixture
from test_stems_folder import RATE, _folder

from automixer import cli_mix, stems_mix
from speechmix import chain, earshot, stems


def tag(*tracks, run="", plugin=earshot.SPEC):  # noqa: F811
    return [{"track": name, "plugin": plugin, "run": run, "params": {}} for name in tracks]


def _mix(folder, out, tags, **options):
    options.setdefault("cache", False)
    stems_mix.mix_folder(str(folder), str(out), track_plugins=tags, **options)
    return sf.read(out, always_2d=True)[0]


def _spoke(audio, second):
    return _db(audio[0, int(second * RATE):int((second + 1) * RATE)]) > -45


def test_two_tagged_tracks_share_one_run_and_the_third_is_left_alone(tmp_path, plugin):  # noqa: F811
    # P0 speaks 0-3 s, P1 3-6 s, P2 6-9 s.
    mix = _mix(_folder(tmp_path, speakers=3), tmp_path / "x.wav", tag("P0", "P1"))
    (bus,) = plugin.heard
    assert bus.shape == (1, 40 * RATE)
    assert (_spoke(bus, 1), _spoke(bus, 4), _spoke(bus, 7)) == (True, True, False)
    assert all(_db(mix[int(a * RATE):int((a + 1) * RATE)]) > -35 for a in (1, 4, 7))


def test_the_plug_in_hears_them_before_the_levelling(tmp_path, plugin):  # noqa: F811
    """Its level is the recording's: the chain takes each track to its own level after."""
    folder = _folder(tmp_path, bed=False)
    raw = max(np.abs(sf.read(p)[0]).max() for p in folder.glob("*P0.wav"))
    _mix(folder, tmp_path / "x.wav", tag("P0", "P1"))
    (bus,) = plugin.heard
    assert np.abs(bus[0, RATE:2 * RATE]).max() == pytest.approx(raw, rel=0.1)


def test_a_quiet_guest_is_raised_first_unless_the_levels_are_kept(tmp_path, plugin):  # noqa: F811
    folder = _folder(tmp_path, bed=False)
    (quiet,) = folder.glob("*P1.wav")
    x, _ = sf.read(quiet)
    sf.write(quiet, x * 0.25, RATE, subtype="PCM_24")

    def apart():
        bus = plugin.heard.pop()
        return _db(bus[0, RATE:2 * RATE]) - _db(bus[0, 4 * RATE:5 * RATE])

    _mix(folder, tmp_path / "x.wav", tag("P0", "P1"))
    assert abs(apart()) < 1.5
    _mix(folder, tmp_path / "y.wav", tag("P0", "P1"), balance_speakers_max_db=0.0)
    assert apart() == pytest.approx(12.0, abs=1.5)


def test_the_mix_has_what_the_run_made_at_the_target(tmp_path, plugin):  # noqa: F811
    def second_half_away(audio):
        audio[:, 10 * RATE:] = 0.0
        return audio

    folder = _folder(tmp_path, bed=False)
    mix = _mix(folder, tmp_path / "x.wav", tag("P0", "P1"))
    assert abs(pyln.Meter(RATE).integrated_loudness(mix) + 16.0) < 0.8
    plugin.change = second_half_away
    cut = _mix(folder, tmp_path / "y.wav", tag("P0", "P1"))
    assert _db(cut[RATE:9 * RATE]) > -30 and _db(cut[11 * RATE:19 * RATE]) < -80


def test_another_run_of_the_same_plug_in_is_another_bus(tmp_path, plugin):  # noqa: F811
    folder = _folder(tmp_path, speakers=3, bed=False)
    _mix(folder, tmp_path / "x.wav", tag("P0", "P1") + tag("P2", run="2"))
    assert len(plugin.heard) == 2
    voices = sorted(tuple(_spoke(x, s) for s in (1, 4, 7)) for x in plugin.heard)
    assert voices == [(False, False, True), (True, True, False)]


def test_one_tagged_track_is_as_if_it_alone_had_the_plug_in(tmp_path, plugin):  # noqa: F811
    folder = _folder(tmp_path, bed=False)
    _mix(folder, tmp_path / "x.wav", tag("P1"))
    (heard,) = plugin.heard
    assert (_spoke(heard, 1), _spoke(heard, 4)) == (False, True)


def test_the_others_take_the_plug_in_given_for_all(tmp_path, plugin):  # noqa: F811
    folder = _folder(tmp_path, speakers=3, bed=False)
    _mix(folder, tmp_path / "x.wav", tag("P0", "P1"), plugin_path="/x/Other.vst3")
    assert sorted({a[0] for a in plugin.loaded}) == ["/x/Other.vst3", earshot.SPEC]
    assert len(plugin.heard) == 2


def test_a_change_outside_the_bus_does_not_run_it_again(tmp_path, plugin, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AUTOMIXER_CACHE_DIR", str(tmp_path / "cache"))
    folder = _folder(tmp_path, speakers=3)
    first = _mix(folder, tmp_path / "a.wav", tag("P0", "P1"), cache=True, debleed=False)
    again = _mix(folder, tmp_path / "b.wav", tag("P0", "P1"), cache=True, debleed=False)
    assert len(plugin.heard) == 1
    np.testing.assert_allclose(first, again, atol=1e-6)
    (third,) = folder.glob("*P2.wav")
    x, _ = sf.read(third)
    sf.write(third, x * 0.9, RATE, subtype="PCM_24")
    _mix(folder, tmp_path / "c.wav", tag("P0", "P1"), cache=True, debleed=False, mic_duck=False)
    runs = len(plugin.heard)
    sf.write(third, x * 0.8, RATE, subtype="PCM_24")
    _mix(folder, tmp_path / "d.wav", tag("P0", "P1"), cache=True, debleed=False, mic_duck=False)
    assert len(plugin.heard) == runs


@pytest.mark.parametrize(("name", "why"), [("nobody", "no speech track"), ("P", "several"),
                                           ("musiikit", "no speech track")])
def test_a_wrong_track_stops_before_any_work(tmp_path, plugin, monkeypatch, name, why):  # noqa: F811
    monkeypatch.setattr(stems, "process_stem", lambda *a, **k: pytest.fail("worked for nothing"))
    with pytest.raises(stems.StemError, match=why):
        _mix(_folder(tmp_path), tmp_path / "x.wav", tag(name))
    assert not plugin.heard


def test_a_track_is_in_one_bus_only(tmp_path, plugin):  # noqa: F811
    with pytest.raises(stems.StemError, match="twice"):
        _mix(_folder(tmp_path), tmp_path / "x.wav", tag("P0") + tag("p0", run="2"))


def test_the_bar_never_goes_back(tmp_path, plugin):  # noqa: F811
    said = []
    _mix(_folder(tmp_path, speakers=3), tmp_path / "x.wav", tag("P0", "P1"),
         progress=lambda percent, message: said.append(percent))
    assert said == sorted(said) and len({p for p in said if 15 < p < 60}) > 5, said


def _args(*tags, **others):
    given = {"speech_plugins": None, "music_plugins": None, "track_plugin": list(tags),
             "plugin_params": "", "speech_plugins_on_bus": False, "plugin_state": ""}
    return argparse.Namespace(**{**given, **others})


def test_the_flag_names_a_track_a_plug_in_and_a_run(monkeypatch):
    monkeypatch.setattr(earshot, "program", lambda: "/usr/local/bin/earshot")
    args = _args("Olli, studio=earshot", "a=b=earshot#2")
    cli_mix._resolve_plugin_args(args, argparse.ArgumentParser())
    assert args.track_plugin == [
        {"track": "Olli, studio", "plugin": earshot.SPEC, "run": "", "params": {}},
        {"track": "a=b", "plugin": earshot.SPEC, "run": "2", "params": {}}]


@pytest.mark.parametrize("args", [
    _args("earshot"), _args("=earshot"), _args("olli="),
    _args("olli=earshot", speech_plugins_on_bus=True)])
def test_a_flag_that_makes_no_sense_is_refused(monkeypatch, args, capsys):
    monkeypatch.setattr(earshot, "program", lambda: "/usr/local/bin/earshot")
    with pytest.raises(SystemExit) as stopped:
        cli_mix._resolve_plugin_args(args, argparse.ArgumentParser())
    assert stopped.value.code == 2 and "--track-plugin" in capsys.readouterr().err


def test_the_flag_reaches_the_mix_and_plain_files_are_refused(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(earshot, "program", lambda: "/usr/local/bin/earshot")
    monkeypatch.setattr(chain, "require_installed", lambda path: None)
    folder, seen = _folder(tmp_path), []
    monkeypatch.setattr(stems_mix, "mix", lambda *a, **k: seen.append(k["track_plugins"]))
    monkeypatch.setattr(sys, "argv", ["automix", str(folder), "--track-plugin", "P0=earshot"])
    cli_mix.main()
    assert seen == [tag("P0")]
    wav = next(folder.glob("*P0.wav"))
    monkeypatch.setattr(sys, "argv", ["automix", str(wav), "--track-plugin", "P0=earshot"])
    with pytest.raises(SystemExit) as stopped:
        cli_mix.main()
    assert stopped.value.code == 2 and "kuulas folder" in capsys.readouterr().err
