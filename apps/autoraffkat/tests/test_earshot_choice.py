"""Earshot valittavana liitännäisen paikalla: oletuksena pois, ja omilla ehdoillaan."""

from __future__ import annotations

import re
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from autoraffkat.audio import mix
from autoraffkat.model import AudioSettings
from autoraffkat.server.app import AppState, create_app
from speechmix import earshot
from speechmix.errors import ChainError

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


# -- asennus- ja päivitysnappi


OLD = {"state": "old", "version": "26.12.26.1", "needed": "26.12.27.2", "wanted": "26.12.27.2",
       "command": earshot.INSTALL}
READY = {**OLD, "state": "ready", "version": "26.12.27.2"}


@pytest.fixture
def page(monkeypatch):
    now = {"state": dict(OLD)}
    monkeypatch.setattr(earshot, "state", lambda: now["state"])
    state = AppState(xml_path="")
    return TestClient(create_app(state)), state, now


def _done(client):
    for _ in range(200):
        said = client.get("/api/earshot").json()
        if not said["running"]:
            return said
        time.sleep(0.02)
    raise AssertionError("asennus ei päättynyt")


def test_the_button_updates_it_and_the_page_hears_when_it_is_done(page, monkeypatch):
    client, _, now = page
    go = threading.Event()

    def install(cancelled):
        go.wait(5)
        now["state"] = dict(READY)
        return {"version": "26.12.27.2"}

    monkeypatch.setattr(earshot, "install", install)
    assert client.get("/api/earshot").json() == {**OLD, "running": False, "error": ""}
    assert client.post("/api/earshot/install").status_code == 200
    assert client.get("/api/earshot").json()["running"] is True
    assert client.post("/api/earshot/install").status_code == 409, "kaksi asennusta päällekkäin"
    go.set()
    assert _done(client) == {**READY, "running": False, "error": ""}


@pytest.mark.parametrize("error", [ChainError("ei verkkoa"), OSError("ei verkkoa")])
def test_a_failed_update_says_why_and_can_be_tried_again(page, monkeypatch, error):
    client, _, _ = page

    def install(cancelled):
        raise error

    monkeypatch.setattr(earshot, "install", install)
    client.post("/api/earshot/install")
    assert "ei verkkoa" in _done(client)["error"]
    assert client.post("/api/earshot/install").status_code == 200


def test_an_install_can_be_cancelled_and_nothing_is_called_an_error(page, monkeypatch):
    client, _, _ = page

    def install(cancelled):
        for _ in range(500):
            if cancelled():
                raise earshot.InstallCancelled
            time.sleep(0.01)
        pytest.fail("peruutus ei tullut perille")

    monkeypatch.setattr(earshot, "install", install)
    assert client.post("/api/earshot/cancel").json() == {"ok": True}, "ei kesken: ei virhettä"
    for _ in range(2):  # edellisen peruutus ei saa perua seuraavaa ennen kuin sitä pyydetään
        client.post("/api/earshot/install")
        assert client.get("/api/earshot").json()["running"] is True
        client.post("/api/earshot/cancel")
        assert _done(client) == {**OLD, "running": False, "error": ""}


def test_it_is_not_replaced_under_a_running_mix_nor_a_mix_started_under_it(
        page, monkeypatch, scratch_xml):
    client, state, _ = page
    monkeypatch.setattr(earshot, "install", lambda **_: pytest.fail("asennettiin kesken käsittelyn"))
    state.mix_progress["running"] = True
    assert client.post("/api/earshot/install").status_code == 409
    state.mix_progress["running"] = False

    state.xml_path = str(scratch_xml("multicam.fcpxml"))
    state.load()
    state.earshot_job["running"] = True
    monkeypatch.setattr(state, "run_mix", lambda force: None)
    state.settings.audio.plugin_path = earshot.SPEC
    assert client.post("/api/mix").status_code == 409
    state.settings.audio.plugin_path = ""
    assert client.post("/api/mix").status_code == 200
