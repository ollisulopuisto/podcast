"""The speech plug-in once for all voices together, instead of on every track.

The owner, 2026-12-28: Earshot on just the speech bus. One run instead of one per
microphone; the voices are then in one mono file, so they sit in the middle.
"""

from __future__ import annotations

import asyncio
import sys

import numpy as np
import pyloudnorm as pyln
import pytest
import soundfile as sf
from test_stems_folder import RATE, _folder

from automixer import cli_mix, stems_mix
from speechmix import chain, earshot, stems


class Plugin(earshot.Restorer):
    """Writes down what it was given; ``change`` makes the answer. Starts nothing."""

    def __init__(self, change=lambda audio: audio):
        self.change, self.heard, self.progress = change, [], None

    def process(self, audio, rate, reset=True):
        self.heard.append(np.array(audio))
        if self.progress is not None:
            for tenth in range(1, 10):
                self.progress(tenth / 10)
        return self.change(np.array(audio))


@pytest.fixture
def plugin(monkeypatch):
    fake = Plugin()
    fake.loaded = []
    monkeypatch.setattr(chain, "require_installed", lambda path: None)
    monkeypatch.setattr(chain, "load_pool", lambda *a, **k: fake.loaded.append(a) or fake)
    monkeypatch.setattr(earshot, "identity", lambda: "one")
    return fake


def _mix(folder, out, **options):
    options.setdefault("cache", False)
    stems_mix.mix_folder(str(folder), str(out), plugin_path=earshot.SPEC, **options)
    return sf.read(out, always_2d=True)[0]


def _db(x):
    return 20 * np.log10(np.sqrt(np.mean(np.square(x))) + 1e-12)


def test_it_runs_once_on_both_voices_and_never_hears_the_music(tmp_path, plugin):
    folder = _folder(tmp_path)
    _mix(folder, tmp_path / "each.wav")
    assert len(plugin.heard) == 2
    plugin.heard.clear()

    mix = _mix(folder, tmp_path / "bus.wav", speech_plugins_on_bus=True)
    assert len(plugin.heard) == 1
    (bus,) = plugin.heard
    assert bus.shape == (1, 40 * RATE)
    # P0 speaks 0-3 s, P1 3-6 s; from 22.5 s only the bed plays.
    assert _db(bus[0, RATE:2 * RATE]) > -40 and _db(bus[0, 4 * RATE:5 * RATE]) > -40
    pause = slice(int(22.5 * RATE), int(25.5 * RATE))
    assert _db(bus[0, pause]) < -50 < _db(mix[pause]), "the bed is in the mix, not in the bus"


def test_the_mix_has_what_the_plug_in_made_in_the_middle_and_at_the_target(tmp_path, plugin):
    folder = _folder(tmp_path, bed=False)
    plain = _mix(folder, tmp_path / "plain.wav", speech_plugins_on_bus=True)
    np.testing.assert_allclose(plain[:, 0], plain[:, 1], atol=2e-6)
    assert abs(pyln.Meter(RATE).integrated_loudness(plain) + 16.0) < 0.6

    def second_half_away(audio):
        audio[:, 10 * RATE:] = 0.0
        return audio

    plugin.change = second_half_away
    cut = _mix(folder, tmp_path / "cut.wav", speech_plugins_on_bus=True)
    assert _db(cut[RATE:9 * RATE]) > -30
    assert _db(cut[11 * RATE:19 * RATE]) < -90


def test_the_speakers_keep_their_balance_on_the_bus(tmp_path, plugin):
    """What the plug-in gets is the balanced, ducked sum, not the raw microphones."""
    folder = _folder(tmp_path, bed=False, gains=None)
    _mix(folder, tmp_path / "bus.wav", speech_plugins_on_bus=True)
    (bus,) = plugin.heard
    first, second = _db(bus[0, RATE:2 * RATE]), _db(bus[0, 4 * RATE:5 * RATE])
    assert abs(first - second) < 1.5


def test_one_microphone_is_treated_as_before(tmp_path, plugin):
    """A bus of one is that track, and it is cleaned before it is amplified."""
    folder = _folder(tmp_path, speakers=1, bed=False)
    one = _mix(folder, tmp_path / "one.wav")
    two = _mix(folder, tmp_path / "two.wav", speech_plugins_on_bus=True)
    np.testing.assert_array_equal(one, two)


def test_a_second_mix_takes_the_bus_from_the_cache(tmp_path, plugin, monkeypatch):
    monkeypatch.setenv("AUTOMIXER_CACHE_DIR", str(tmp_path / "cache"))
    folder = _folder(tmp_path)
    first = _mix(folder, tmp_path / "a.wav", speech_plugins_on_bus=True, cache=True)
    again = _mix(folder, tmp_path / "b.wav", speech_plugins_on_bus=True, cache=True)
    assert len(plugin.heard) == 1 and len(plugin.loaded) == 1
    np.testing.assert_allclose(first, again, atol=1e-6)
    monkeypatch.setattr(earshot, "identity", lambda: "two")
    _mix(folder, tmp_path / "c.wav", speech_plugins_on_bus=True, cache=True)
    assert len(plugin.heard) == 2, "another version gives another sound"


def test_a_plug_in_that_moves_the_bus_is_refused(tmp_path, plugin):
    plugin.change = lambda audio: np.roll(audio, 960, axis=1)
    folder = _folder(tmp_path, bed=False)
    monkey = "/x/Mover.vst3"
    with pytest.raises(stems.StemError, match=r"960|20"):
        stems_mix.mix_folder(str(folder), str(tmp_path / "x.wav"), plugin_path=monkey,
                             cache=False, speech_plugins_on_bus=True)
    assert not (tmp_path / "x.wav").exists()
    assert not list(tmp_path.glob("automixer-*"))


def test_the_bar_moves_during_the_bus_and_never_back(tmp_path, plugin):
    said = []
    _mix(_folder(tmp_path), tmp_path / "x.wav", speech_plugins_on_bus=True,
         progress=lambda percent, message: said.append((percent, message)))
    percents = [percent for percent, _ in said]
    assert percents == sorted(percents)
    during = {percent for percent, message in said if "speech bus" in message}
    assert max(during) - min(during) >= 25, said


def test_a_missing_plug_in_stops_before_the_tracks_are_processed(tmp_path, monkeypatch):
    def missing(path):
        raise chain.ChainError("not installed")

    monkeypatch.setattr(chain, "require_installed", missing)
    monkeypatch.setattr(stems, "process_stem", lambda *a, **k: pytest.fail("worked for nothing"))
    with pytest.raises(chain.ChainError, match="not installed"):
        _mix(_folder(tmp_path), tmp_path / "x.wav", speech_plugins_on_bus=True)


def test_params_of_one_track_are_said_to_be_left_out(tmp_path, plugin, capsys):
    _mix(_folder(tmp_path), tmp_path / "x.wav", speech_plugins_on_bus=True,
         track_params={"p0": {"earshot": {"mix": 50.0}}})
    assert "per-track parameters are not used" in capsys.readouterr().out


def test_the_flag_reaches_the_mix(tmp_path, monkeypatch):
    folder = _folder(tmp_path)
    seen = []
    monkeypatch.setattr(stems_mix, "mix", lambda *a, **k: seen.append(k["speech_plugins_on_bus"]))
    for extra in ([], ["--speech-plugins-on-bus"]):
        monkeypatch.setattr(sys, "argv", ["automix", str(folder), *extra])
        cli_mix.main()
    assert seen == [False, True]


@pytest.mark.mlx
def test_the_mixer_in_memory_does_the_same(tmp_path, plugin):
    t = np.arange(RATE * 6) / RATE
    rng = np.random.default_rng(1)
    for i, name in enumerate(("olli", "panu")):
        gate = ((t // 1.0) % 2 == i).astype(float)
        voice = 0.2 * np.sin(2 * np.pi * (130 + 60 * i) * t) * gate
        sf.write(tmp_path / f"{name}.wav",
                 (voice + 1e-3 * rng.normal(size=t.size)).astype(np.float32), RATE)
    config = {
        "target_lufs": -16.0, "output_path": str(tmp_path / "mix.wav"),
        "tracks": [{"name": n, "path": str(tmp_path / f"{n}.wav"), "type": "speech"}
                   for n in ("olli", "panu")],
        "buses": {"speech": {"plugins_on_bus": True, "processors": [
            {"type": "plugin", "path": earshot.SPEC, "params": {}}]}},
    }
    cli_mix.Mixer(config).run()
    assert [x.shape for x in plugin.heard] == [(1, RATE * 6)]
    mix, _ = sf.read(tmp_path / "mix.wav", always_2d=True)
    np.testing.assert_allclose(mix[:, 0], mix[:, 1], atol=2e-6)
    assert _db(mix) > -30


@pytest.mark.mlx
def test_the_terminal_interface_has_the_choice(tmp_path):
    from textual.widgets import Checkbox

    from automixer.app import AutomixerApp

    async def scenario():
        app = AutomixerApp(work_dir=str(tmp_path))
        async with app.run_test() as pilot:
            app.sync_config_from_ui()
            assert app.config["buses"]["speech"]["plugins_on_bus"] is False
            app.query_one("#speech_plugins_on_bus", Checkbox).value = True
            await pilot.pause()
            app.sync_config_from_ui()
            assert app.config["buses"]["speech"]["plugins_on_bus"] is True

    asyncio.run(scenario())
