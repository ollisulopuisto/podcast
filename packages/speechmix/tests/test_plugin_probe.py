"""Liitännäisen parametrikysely omassa prosessissaan, ja soitinten torjunta.

Vika: liitännäisen valinta latasi liitännäisen sovelluksen omassa
prosessissa (``chain.parameter_specs``). Natiivi kaatuminen (SIGSEGV) vei
koko sovelluksen, eikä Pythonin ``except`` näe sellaista. DX7 V (soitin)
kaatoi sovelluksen näin pääsäikeessä.
"""

from __future__ import annotations

import json
import subprocess

import pedalboard
import pytest

from speechmix import chain, editor


def _run(monkeypatch, completed):
    seen = {}

    def fake(command, **kwargs):
        seen["command"] = command
        seen["spec"] = json.loads(kwargs["input"])
        return completed(command)

    monkeypatch.setattr(editor.subprocess, "run", fake)
    return seen


def test_the_parameter_query_runs_in_a_child_and_returns_its_specs(monkeypatch):
    specs = [{"name": "mix", "type": "float", "value": 50.0}]
    line = json.dumps({"kind": "specs", "specs": specs, "total": 7}) + "\n"
    seen = _run(monkeypatch, lambda c: subprocess.CompletedProcess(c, 0, line, ""))

    assert editor.probe_specs("/p/x.vst3") == (specs, 7)
    assert seen["spec"]["mode"] == "specs"
    assert seen["spec"]["plugin_path"] == "/p/x.vst3"
    assert seen["command"][1:] == ["-m", "speechmix.editor"]


def test_a_child_killed_by_a_signal_is_a_readable_error_not_a_dead_host(monkeypatch):
    # SIGSEGV: returncode -11, ei yhtään riviä ulos.
    _run(monkeypatch, lambda c: subprocess.CompletedProcess(c, -11, "", ""))

    with pytest.raises(chain.ChainError) as err:
        editor.probe_specs("/Library/Audio/Plug-Ins/VST3/DX7 V.vst3")

    text = str(err.value)
    assert "DX7 V.vst3" in text
    assert "crash" in text.lower()


def test_a_child_that_reports_failure_keeps_its_reason(monkeypatch):
    line = json.dumps({"kind": "failed", "error": "Plug-in not found: /x"}) + "\n"
    _run(monkeypatch, lambda c: subprocess.CompletedProcess(c, 1, line, ""))

    with pytest.raises(chain.ChainError, match="not found"):
        editor.probe_specs("/x")


def test_the_child_in_specs_mode_prints_the_specs(monkeypatch, capsys):
    class Plugin:
        parameters = {}

    monkeypatch.setattr(chain, "load_plugin", lambda *a, **k: Plugin())
    monkeypatch.setattr(chain, "parameter_specs", lambda path: ([{"name": "a"}], 3))
    import io
    import sys

    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"mode": "specs", "plugin_path": "/x"}))
    )
    assert editor.main() == 0
    out = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert out[-1] == {"kind": "specs", "specs": [{"name": "a"}], "total": 3}


def test_an_instrument_is_refused_as_an_effect(monkeypatch, tmp_path):
    class Synth:
        is_instrument = True

    path = tmp_path / "DX7 V.vst3"
    path.write_bytes(b"x")
    monkeypatch.setattr(pedalboard, "load_plugin", lambda p: Synth())

    with pytest.raises(chain.ChainError) as err:
        chain.load_plugin(str(path))
    assert "instrument" in str(err.value).lower()


def test_an_effect_still_loads(monkeypatch, tmp_path):
    """Verrokki: torjunta ei koske tavallista efektiä."""

    class Effect:
        is_instrument = False
        parameters: dict = {}

    path = tmp_path / "fx.vst3"
    path.write_bytes(b"x")
    monkeypatch.setattr(pedalboard, "load_plugin", lambda p: Effect())

    assert isinstance(chain.load_plugin(str(path)), Effect)
