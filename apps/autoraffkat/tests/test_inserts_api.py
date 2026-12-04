"""Insertien käyttöliittymä ja rajapinta: lisää, listaa, poista, vie (plan #285, vaihe 4b)."""

import base64
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from autoraffkat.model import (
    ROLE_CLOSE,
    ROLE_GROUP,
    ROLE_MIC,
    ROLE_WIDE,
    Globals,
    TrackConfig,
)
from autoraffkat.server.app import AppState, create_app

STATIC = Path(__file__).resolve().parents[1] / "src" / "autoraffkat" / "server" / "static"

# 1x1 PNG.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


def _roles():
    return {
        "WIDE": TrackConfig(role=ROLE_WIDE),
        "CLOSE_A": TrackConfig(role=ROLE_CLOSE, speaker="Host"),
        "CLOSE_B": TrackConfig(role=ROLE_GROUP, covers=["Host", "Guest"]),
        "host Track1": TrackConfig(role=ROLE_MIC, speaker="Host"),
        "guest Track2": TrackConfig(role=ROLE_MIC, speaker="Guest"),
    }


@pytest.fixture
def loaded(scratch_xml, tmp_path):
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)
    client = TestClient(create_app(state))
    latest = client.post(
        "/api/settings",
        json={"tracks": {k: v.to_json() for k, v in _roles().items()},
              "globals": Globals().to_json()},
    ).json()
    assert latest.get("ok"), latest.get("problems")
    image = tmp_path / "kuva.png"
    image.write_bytes(PNG)
    return client, state, str(image), latest


_PICKED = [""]


@pytest.fixture(autouse=True)
def _native_picker(monkeypatch):
    """Natiivi valintaikkuna korvataan: se palauttaa sen mitä testi viimeksi asetti."""
    from autoraffkat.server import app as server

    monkeypatch.setattr(server.pick, "has_native_picker", lambda: True)
    monkeypatch.setattr(server.pick, "native_file", lambda *a, **k: _PICKED[0])


def _pick(client, path):
    _PICKED[0] = path
    return client.post("/api/pick-file", json={"title": "Kuva"}).json()


def _add(client, image, **over):
    """Käyttöliittymän tapa: valitse tiedosto, lisää tunnisteella (ei polkua)."""
    body = {"token": _pick(client, image).get("token", ""), "kind": "image", "time": 2.0,
            "duration": 3.0}
    body.update(over)
    return client.post("/api/inserts", json=body)


def test_an_image_insert_is_anchored_listed_and_reported(loaded):
    client, state, image, _ = loaded

    res = _add(client, image)

    assert res.status_code == 200, res.text
    assert len(state.settings.inserts) == 1
    ins = state.settings.inserts[0]
    assert ins.anchor_file == "timeline"
    again = client.post("/api/settings", json={}).json()
    (row,) = again["inserts"]
    assert row["id"] == ins.id
    assert row["status"] == "kept"
    assert row["start"] is not None and row["end"] > row["start"]


def test_inserts_are_saved_with_the_project(loaded):
    from autoraffkat import project

    client, state, image, _ = loaded
    assert _add(client, image).status_code == 200

    saved = project.load(state.xml_path)

    assert [i.path for i in saved.inserts] == [image]


def test_a_time_outside_the_programme_is_refused(loaded):
    client, state, image, _ = loaded

    res = _add(client, image, time=100000.0)

    assert res.status_code == 400
    assert state.settings.inserts == []


def test_an_image_needs_a_duration(loaded):
    client, _, image, _ = loaded

    assert _add(client, image, duration=0).status_code == 400


def test_a_missing_file_is_refused(loaded):
    client, _, image, _ = loaded

    assert _add(client, image + ".puuttuu").status_code == 400


def test_a_vertical_project_refuses_inserts(loaded):
    client, state, image, _ = loaded
    state.settings.globals.vertical = True

    res = _add(client, image)

    assert res.status_code == 400
    assert state.settings.inserts == []


def test_an_insert_can_be_removed(loaded):
    client, state, image, _ = loaded
    _add(client, image)
    ident = state.settings.inserts[0].id

    res = client.delete(f"/api/inserts/{ident}")

    assert res.status_code == 200
    assert state.settings.inserts == []
    assert client.delete(f"/api/inserts/{ident}").status_code == 404


def test_the_export_writes_a_kept_insert_on_lane_4(loaded):
    client, _state, image, _ = loaded
    _add(client, image)

    res = client.post("/api/export", json={})

    assert res.status_code == 200, res.text
    body = res.json()
    assert 'lane="4"' in Path(body["path"]).read_text(encoding="utf-8")
    assert [r["status"] for r in body["inserts"]] == ["kept"]


def test_an_export_without_inserts_has_no_lane_4(loaded):
    client, _, _, _ = loaded

    body = client.post("/api/export", json={}).json()

    assert 'lane="4"' not in Path(body["path"]).read_text(encoding="utf-8")
    assert body["inserts"] == []


def test_the_page_has_an_inserts_panel_with_both_languages():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    strings = (STATIC / "i18n.js").read_text(encoding="utf-8")

    assert 'id="inserts-panel"' in html
    assert strings.count("'inserts.title'") == 2  # fi ja en


def test_a_non_media_extension_is_refused(loaded, tmp_path):
    client, state, _, _ = loaded
    other = tmp_path / "salaisuus.txt"
    other.write_text("ei media")

    res = _add(client, str(other))

    assert res.status_code == 400
    assert state.settings.inserts == []


def test_the_path_is_stored_resolved(loaded, tmp_path):
    client, state, image, _ = loaded
    (tmp_path / "alikansio").mkdir()
    indirect = str(tmp_path / "alikansio" / ".." / "kuva.png")

    assert _add(client, indirect).status_code == 200
    assert state.settings.inserts[0].path == str(Path(image).resolve())


def test_the_picker_returns_a_token_for_a_media_file_and_none_for_other_paths(loaded, tmp_path):
    client, _, image, _ = loaded

    assert _pick(client, image).get("token")
    assert not _pick(client, image + ".puuttuu").get("token")
    other = tmp_path / "x.txt"
    other.write_text("ei")
    assert not _pick(client, str(other)).get("token")


def test_a_raw_path_in_the_request_is_not_accepted(loaded):
    client, state, image, _ = loaded

    res = client.post("/api/inserts", json={"path": image, "kind": "image", "time": 2.0,
                                             "duration": 3.0})

    assert res.status_code == 400
    assert state.settings.inserts == []


def test_an_unknown_token_is_refused(loaded):
    client, state, _, _ = loaded

    res = _add(client, "/x/ei-ole.png", token="arvattu")

    assert res.status_code == 400
    assert state.settings.inserts == []
