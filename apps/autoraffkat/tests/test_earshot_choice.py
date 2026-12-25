"""Earshot valittavana liitännäisen paikalla: oletuksena pois, ja omilla ehdoillaan."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from autoraffkat.audio import mix
from autoraffkat.model import AudioSettings
from autoraffkat.server.app import AppState, create_app
from speechmix import earshot

STATIC = Path(mix.__file__).parents[1] / "server" / "static"


@pytest.fixture
def installed(monkeypatch):
    monkeypatch.setattr(earshot, "program", lambda: "/usr/local/bin/earshot")


def test_nothing_is_restored_unless_asked():
    assert AudioSettings().plugin_path == ""


def test_it_can_be_chosen_and_kept(installed, scratch_xml):
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    client = TestClient(create_app(state))
    assert {"name": "Earshot", "path": earshot.SPEC} in client.get("/api/plugins").json()["plugins"]
    client.post("/api/settings", json={
        "tracks": {}, "globals": {}, "audio": {"plugin_path": earshot.SPEC}})
    assert state.settings.audio.plugin_path == earshot.SPEC
    answer = client.get("/api/plugin-params", params={"path": earshot.SPEC})
    assert (answer.status_code, answer.json()) == (200, {"params": [], "total": 0})


def test_a_project_that_wants_it_on_a_mac_without_it_says_how_to_install(monkeypatch):
    monkeypatch.setattr(earshot, "program", lambda: None)
    client = TestClient(create_app(AppState(xml_path="")))
    answer = client.get("/api/plugin-params", params={"path": earshot.SPEC})
    assert answer.status_code == 400
    assert "uv tool install" in answer.json()["detail"]


def test_the_bar_moves_during_the_long_stage_and_the_log_stays_short(monkeypatch, capsys):
    """Palautus kestää raidan mitan. Edistyminen tulee prosentteina, mutta loki
    ei saa täyttyä sadasta rivistä, joista jokainen väittää vaiheen valmistuneen."""
    def fake(job, settings, plugin, start, stage, *rest):
        for share in np.linspace(0.05, 0.8, 50):
            stage("restoring", float(share))
        stage("plugin", 0.85)
        return 0.0

    monkeypatch.setattr(mix, "_run_one", fake)
    monkeypatch.setattr(mix, "_record", lambda *_: None)
    job = {"key": "a", "name": "a.wav", "source": "/ei/ole.wav", "weight": 1.0}
    said = []
    mix._run_todo(mix.MixResult(),
                  [job], [job], AudioSettings(), None, 0.0, said.append, 0.0, 0.0, 1.0)
    during = [p["fraction"] for p in said if p["stage"] == "restoring"]
    assert len(during) == 50 and during == sorted(during) and during[-1] > 0.7
    log = capsys.readouterr().out
    assert "restoring" not in log and "plugin" in log


def test_the_page_names_the_stage_in_both_languages_and_hides_what_it_lacks():
    words = (STATIC / "i18n.js").read_text(encoding="utf-8")
    for key in ("audio.stage.restoring", "audio.earshotHint"):
        assert len(re.findall(rf"'{re.escape(key)}':", words)) == 2, key
    page = (STATIC / "app.js").read_text(encoding="utf-8")
    assert f"const EARSHOT = '{earshot.SPEC}';" in page
