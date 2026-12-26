"""Earshot as the speech plug-in: the cache, the bar and where it may not be used."""

from __future__ import annotations

import argparse
import sys

import pytest
from test_stems_folder import _folder

from automixer import cli_mix, stem_cache, stems_mix
from speechmix import chain, earshot, stems


@pytest.fixture
def installed(monkeypatch):
    monkeypatch.setattr(earshot, "program", lambda: "/usr/local/bin/earshot")


def test_another_version_of_it_is_another_cache_entry(monkeypatch):
    monkeypatch.setattr(earshot, "identity", lambda: "one")
    first = stem_cache.plugin_digest(earshot.SPEC)
    assert first == stem_cache.plugin_digest(earshot.SPEC)
    monkeypatch.setattr(earshot, "identity", lambda: "two")
    assert stem_cache.plugin_digest(earshot.SPEC) != first


def test_a_name_is_enough_for_the_speech(installed):
    args = argparse.Namespace(speech_plugins=["earshot"], music_plugins=None)
    cli_mix._resolve_plugin_args(args, argparse.ArgumentParser())
    assert args.speech_plugins == [earshot.SPEC]


def test_it_is_not_for_music(installed, capsys):
    """It takes everything that is not a voice for damage."""
    args = argparse.Namespace(speech_plugins=None, music_plugins=["earshot"])
    with pytest.raises(SystemExit) as stopped:
        cli_mix._resolve_plugin_args(args, argparse.ArgumentParser())
    assert stopped.value.code == 2
    assert "speech" in capsys.readouterr().err


def test_the_bar_moves_while_it_works_and_never_back(tmp_path, monkeypatch):
    real = stems.process_stem

    def slow(job, settings, plugin, start, stage, *rest):
        for tenth in range(1, 10):
            stage("restoring", tenth / 10)
        return real(job, settings, plugin, start, stage, *rest)

    monkeypatch.setattr(chain, "load_pool", lambda *a, **k: None)
    monkeypatch.setattr(stems, "process_stem", slow)
    monkeypatch.setattr(earshot, "identity", lambda: "one")
    folder = _folder(tmp_path)
    said = []
    stems_mix.mix_folder(str(folder), str(tmp_path / "out.wav"), plugin_path=earshot.SPEC,
                         cache=False, progress=lambda percent, message: said.append((percent, message)))
    percents = [percent for percent, _ in said]
    assert percents == sorted(percents)
    during = {percent for percent, message in said if "restoring" in message}
    assert len(during) > 5, said


@pytest.mark.skipif(sys.platform != "darwin", reason="the terminal interface needs MLX")
def test_the_terminal_interface_offers_it_for_speech_only(installed):
    from automixer.app import plugins_for

    listed = ["/x/Some.vst3", earshot.SPEC]
    assert plugins_for("speech_plugin_list", listed) == listed
    assert plugins_for("music_plugin_list", listed) == ["/x/Some.vst3"]
