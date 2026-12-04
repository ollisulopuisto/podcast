"""Mediasynkan API pitää pitkän mittauksen taustatyönä ja näyttää tilan."""

import os

from fastapi.testclient import TestClient

from autoraffkat import media_import
from autoraffkat.server import app as server_app
from autoraffkat.server.app import AppState, create_app


def _media(tmp_path, monkeypatch):
    camera = tmp_path / "camera.mp4"
    microphone = tmp_path / "Peter.wav"
    camera.touch()
    microphone.touch()
    metadata = {
        str(camera): {
            "duration": 18.0,
            "video": {"width": 1920, "height": 1080, "fps": 25.0},
            "audio": {"channels": 2, "rate": 48000},
        },
        str(microphone): {
            "duration": 17.0,
            "audio": {"channels": 1, "rate": 48000},
        },
    }
    monkeypatch.setattr(media_import.probe, "info", metadata.__getitem__)
    return camera, microphone


def test_media_inspect_returns_sync_reference_candidates(tmp_path, monkeypatch):
    camera, microphone = _media(tmp_path, monkeypatch)
    client = TestClient(create_app(AppState(xml_path="")))

    response = client.post("/api/media/inspect", json={"paths": [str(camera), str(microphone)]})

    assert response.status_code == 200
    assert response.json()["references"] == [str(camera)]
    assert [item["name"] for item in response.json()["sources"]] == ["camera", "Peter"]


def test_media_inspect_accepts_an_incomplete_selection(tmp_path, monkeypatch):
    """Kamerat ja mikit eri hakemistoissa: ensimmäinen poiminta on jompaa
    kumpaa lajia, ja paneelin pitää avautua lisäystä varten. Arviointi ja
    aikajanan luonti vaativat edelleen täyden valinnan."""
    camera, microphone = _media(tmp_path, monkeypatch)
    client = TestClient(create_app(AppState(xml_path="")))

    only_camera = client.post("/api/media/inspect", json={"paths": [str(camera)]})
    only_microphone = client.post("/api/media/inspect", json={"paths": [str(microphone)]})

    assert only_camera.status_code == 200
    assert only_camera.json()["references"] == [str(camera)]
    assert only_microphone.status_code == 200
    assert only_microphone.json()["references"] == []


def test_media_estimate_status_reports_completed_review(tmp_path, monkeypatch):
    camera, microphone = _media(tmp_path, monkeypatch)

    def estimate(paths, *, reference_path, progress, window="auto"):
        progress("camera", 0.5)
        progress("Peter", 1.0)
        return {
            "reference": reference_path,
            "tracks": [{
                "path": paths[1], "name": "Peter", "shift_seconds": 0.24,
                "correlation": 0.91, "error": "",
            }],
        }

    monkeypatch.setattr(server_app.media_import, "estimate_sync", estimate)

    class ImmediateThread:
        def __init__(self, *, target, daemon, name):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(server_app.threading, "Thread", ImmediateThread)
    client = TestClient(create_app(AppState(xml_path="")))
    response = client.post(
        "/api/media/estimate",
        json={"paths": [str(camera), str(microphone)], "reference": str(camera)},
    )

    assert response.status_code == 202
    status = client.get("/api/state").json()["media_sync"]
    assert status["ready"] is True
    assert status["fraction"] == 1.0
    assert status["result"]["tracks"][0]["shift_seconds"] == 0.24


def test_media_import_requires_reviewed_shifts_and_returns_source_xml(tmp_path, monkeypatch):
    camera, microphone = _media(tmp_path, monkeypatch)
    client = TestClient(create_app(AppState(xml_path="")))

    response = client.post(
        "/api/media/import",
        json={"paths": [str(camera), str(microphone)], "shifts": {str(microphone): 0.5}},
    )

    assert response.status_code == 200
    path = response.json()["path"]
    assert path.endswith("autoraffkat-source.fcpxml")
    assert "<fcpxml" in __import__("pathlib").Path(path).read_text(encoding="utf-8")


def test_media_picker_returns_multiple_paths(tmp_path, monkeypatch):
    selected = [str(tmp_path / "camera.mp4"), str(tmp_path / "mic.wav")]
    monkeypatch.setattr(server_app.pick, "has_native_picker", lambda: True)
    monkeypatch.setattr(server_app.pick, "native_many", lambda *_args, **_kwargs: selected)
    client = TestClient(create_app(AppState(xml_path="")))

    response = client.post("/api/pick-media")

    assert response.json() == {"paths": selected}


def test_media_estimate_passes_window_through(tmp_path, monkeypatch):
    camera, microphone = _media(tmp_path, monkeypatch)
    seen = {}

    def estimate(paths, *, reference_path, progress, window="auto"):
        seen["window"] = window
        return {"reference": reference_path, "tracks": []}

    monkeypatch.setattr(server_app.media_import, "estimate_sync", estimate)

    class ImmediateThread:
        def __init__(self, *, target, daemon, name):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(server_app.threading, "Thread", ImmediateThread)
    client = TestClient(create_app(AppState(xml_path="")))

    response = client.post(
        "/api/media/estimate",
        json={"paths": [str(camera), str(microphone)],
              "reference": str(camera), "window": "1800"},
    )

    assert response.status_code == 202
    assert seen["window"] == 1800.0


def test_media_estimate_rejects_invalid_window(tmp_path, monkeypatch):
    camera, microphone = _media(tmp_path, monkeypatch)
    client = TestClient(create_app(AppState(xml_path="")))

    response = client.post(
        "/api/media/estimate",
        json={"paths": [str(camera), str(microphone)],
              "reference": str(camera), "window": "sideways"},
    )

    assert response.status_code == 400


def _preview_harness(tmp_path, monkeypatch):
    """Valeverhot ja -renderöinti: API-testi ei koske ffmpeg:iin."""
    import numpy as np

    camera, microphone = _media(tmp_path, monkeypatch)
    envelopes = {
        str(camera): np.random.default_rng(3).normal(size=1000),
        str(microphone): np.random.default_rng(4).normal(size=1000),
    }
    monkeypatch.setattr(server_app, "envelope_for", lambda path, cache_dir=None: envelopes[path])
    monkeypatch.setattr(server_app, "cache_dir", lambda: str(tmp_path / "cache"))

    def fake_render(paths, reference_path, shifts, start, duration, output_path):
        with open(output_path, "wb") as handle:
            handle.write(b"fake mp4")
        return output_path

    monkeypatch.setattr(server_app.media_import, "render_preview_clip", fake_render)
    return camera, microphone


def test_media_preview_renders_and_serves_clip(tmp_path, monkeypatch):
    camera, microphone = _preview_harness(tmp_path, monkeypatch)
    client = TestClient(create_app(AppState(xml_path="")))
    client.post("/api/media/inspect", json={"paths": [str(camera), str(microphone)]})

    response = client.post(
        "/api/media/preview",
        json={
            "paths": [str(camera), str(microphone)],
            "reference": str(camera),
            "shifts": {str(microphone): 1.25},
            "kind": "all",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["url"].startswith("/api/media/preview/")
    assert body["duration"] == media_import.PREVIEW_ALL_SECONDS

    clip = client.get(body["url"])
    assert clip.status_code == 200
    assert clip.headers["content-type"] == "video/mp4"
    assert clip.content == b"fake mp4"


def test_media_preview_validates_request(tmp_path, monkeypatch):
    camera, microphone = _preview_harness(tmp_path, monkeypatch)
    client = TestClient(create_app(AppState(xml_path="")))
    base = {
        "paths": [str(camera), str(microphone)],
        "reference": str(camera),
        "shifts": {str(microphone): 0.0},
    }

    assert client.post("/api/media/preview", json={**base, "kind": "sideways"}).status_code == 400
    assert client.post("/api/media/preview", json={**base, "kind": "speaker"}).status_code == 400
    assert client.post(
        "/api/media/preview", json={"paths": [str(camera)], "reference": str(camera)}
    ).status_code == 400


def test_media_preview_speaker_uses_shorter_span(tmp_path, monkeypatch):
    camera, microphone = _preview_harness(tmp_path, monkeypatch)
    client = TestClient(create_app(AppState(xml_path="")))
    client.post("/api/media/inspect", json={"paths": [str(camera), str(microphone)]})

    response = client.post(
        "/api/media/preview",
        json={
            "paths": [str(camera), str(microphone)],
            "reference": str(camera),
            "shifts": {str(microphone): 0.0},
            "kind": "speaker",
            "target": str(microphone),
        },
    )

    assert response.status_code == 200
    assert response.json()["duration"] == media_import.PREVIEW_SPEAKER_SECONDS


def test_media_preview_file_guards_name(tmp_path, monkeypatch):
    client = TestClient(create_app(AppState(xml_path="")))

    assert client.get("/api/media/preview/../etc/passwd").status_code in (400, 404)
    assert client.get("/api/media/preview/not-a-hash.mp4").status_code == 400
    assert client.get(
        "/api/media/preview/" + "0" * 40 + ".mp4"
    ).status_code == 404


def test_media_preview_requires_inspected_paths(tmp_path, monkeypatch):
    camera, microphone = _preview_harness(tmp_path, monkeypatch)
    client = TestClient(create_app(AppState(xml_path="")))
    payload = {
        "paths": [str(camera), str(microphone)],
        "reference": str(camera),
        "shifts": {str(microphone): 0.0},
        "kind": "all",
    }

    # Ilman inspect-kutsua polut ovat tuntemattomia: ei rendata.
    assert client.post("/api/media/preview", json=payload).status_code == 400

    client.post("/api/media/inspect", json={"paths": [str(camera), str(microphone)]})
    assert client.post("/api/media/preview", json=payload).status_code == 200

def test_media_preview_accepts_relative_paths(tmp_path, monkeypatch):
    """Selain voi pitää alkuperäiset suhteelliset polut: ne normalisoidaan
    kuten inspect_mediassa, joten kelvollinen valinta ei kärähdä 400:een."""
    camera, microphone = _preview_harness(tmp_path, monkeypatch)
    client = TestClient(create_app(AppState(xml_path="")))
    client.post("/api/media/inspect", json={"paths": [str(camera), str(microphone)]})

    monkeypatch.chdir(tmp_path)
    response = client.post(
        "/api/media/preview",
        json={
            "paths": ["camera.mp4", "Peter.wav"],
            "reference": "camera.mp4",
            "shifts": {str(microphone): 0.0},
            "kind": "all",
        },
    )
    assert response.status_code == 200, response.json()


def test_media_preview_errors_are_translated(tmp_path, monkeypatch):
    """Esikatselun virheet tulevat käännösluettelosta: suomeksi kun suomi
    on valittuna, englanniksi muuten."""
    from autoraffkat import i18n

    camera, microphone = _preview_harness(tmp_path, monkeypatch)
    client = TestClient(create_app(AppState(xml_path="")))

    token = i18n._current.set("fi")
    try:
        response = client.post(
            "/api/media/preview",
            json={
                "paths": [str(camera), str(microphone)],
                "reference": str(camera),
                "shifts": {},
                "kind": "all",
            },
        )
        assert response.status_code == 400
        assert response.json()["detail"] == i18n.CATALOG["media.inspect_first"]["fi"]

        # Lukemisvirhe inspectin jälkeen (tiedosto katoaa tai oikeudet
        # menevät ennen statia): virhekin on suomeksi. inspect ja tilastot
        # lavastetaan, jotta päästään juuri tähän haaraan.
        from types import SimpleNamespace

        client.post("/api/media/inspect", json={"paths": [str(camera), str(microphone)]})
        monkeypatch.setattr(
            server_app.media_import, "inspect_media",
            lambda paths: [
                SimpleNamespace(path=str(camera), has_video=True, has_audio=True),
                SimpleNamespace(path=str(microphone), has_video=False, has_audio=True),
            ],
        )
        real_stat = os.stat

        def broken_stat(path, *args, **kwargs):
            if str(path) == str(microphone):
                raise OSError("poistettu")
            return real_stat(path, *args, **kwargs)

        monkeypatch.setattr(os, "stat", broken_stat)
        response = client.post(
            "/api/media/preview",
            json={
                "paths": [str(camera), str(microphone)],
                "reference": str(camera),
                "shifts": {},
                "kind": "all",
            },
        )
        assert response.status_code == 400
        detail = response.json()["detail"]
        assert detail.startswith("Mediatiedostoa ei voi lukea"), detail
    finally:
        i18n._current.reset(token)

def test_media_preview_rejects_non_string_fields_with_400(tmp_path, monkeypatch):
    """JSON-kenttä voi olla numero: normalisointi ei saa kaatua 500:ksi
    vaan vastaus on 400 kuten ennen, ja «all»-esikatselu jättää targetin
    huomiotta kuten ennenkin."""
    camera, microphone = _preview_harness(tmp_path, monkeypatch)
    client = TestClient(create_app(AppState(xml_path="")))
    client.post("/api/media/inspect", json={"paths": [str(camera), str(microphone)]})
    base = {
        "paths": [str(camera), str(microphone)],
        "reference": str(camera),
        "shifts": {},
        "kind": "all",
    }

    response = client.post("/api/media/preview", json={**base, "reference": 123})
    assert response.status_code == 400  # ei 500

    response = client.post("/api/media/preview", json={**base, "target": 123})
    assert response.status_code == 200, response.json()  # target jätetään huomiotta

    response = client.post(
        "/api/media/preview", json={**base, "kind": "speaker", "target": 123})
    assert response.status_code == 400

def test_media_preview_links_follow_the_selection(tmp_path, monkeypatch):
    """Esikatselulinkki elää valinnan mukana: uusi inspect mitätöi vanhat
    linkit (404), ja uudelleenrendaus samalla valinnalla toimii jälleen."""
    camera, microphone = _preview_harness(tmp_path, monkeypatch)
    client = TestClient(create_app(AppState(xml_path="")))

    def render():
        return client.post(
            "/api/media/preview",
            json={
                "paths": [str(camera), str(microphone)],
                "reference": str(camera),
                "shifts": {},
                "kind": "all",
            },
        )

    client.post("/api/media/inspect", json={"paths": [str(camera), str(microphone)]})
    url = render().json()["url"]
    assert client.get(url).status_code == 200

    # Valinta tehdään uudestaan: vanha linkki ei enää palauta mitään.
    client.post("/api/media/inspect", json={"paths": [str(camera), str(microphone)]})
    assert client.get(url).status_code == 404

    # Sama valinta rendataan uudelleen: sama välimuistitiedosto kelpaa.
    assert render().json()["url"] == url
    assert client.get(url).status_code == 200


def test_media_preview_and_estimate_errors_are_translated(tmp_path, monkeypatch):
    # Käyttäjälle näkyvät virheet käyvät t():n kautta: oletuskielellä (fi)
    # vastaus ei saa olla englanninkielinen literaali. (Devin-löydös #222.)
    camera, microphone = _preview_harness(tmp_path, monkeypatch)
    client = TestClient(create_app(AppState(xml_path="")))
    base = {"paths": [str(camera), str(microphone)], "reference": str(camera)}

    response = client.post(
        "/api/media/preview", json={**base, "shifts": {}, "kind": "sideways"}
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Tuntematon esikatselun laji."

    response = client.post("/api/media/estimate", json={**base, "window": "sideways"})
    assert response.status_code == 400
    assert response.json()["detail"] == "Virheellinen synkkausikkuna."

    response = client.get("/api/media/preview/not-a-hash.mp4")
    assert response.status_code == 400
    assert response.json()["detail"] == "Virheellinen esikatselun nimi."


def _estimate_body(camera, microphone, window="auto"):
    return {"paths": [str(camera), str(microphone)],
            "reference": str(camera), "window": window}


def test_media_estimate_attaches_to_identical_running_estimate(tmp_path, monkeypatch):
    camera, microphone = _media(tmp_path, monkeypatch)
    starts = []

    class HeldThread:
        def __init__(self, *, target, daemon, name):
            pass

        def start(self):
            starts.append(1)

        def is_alive(self):
            return True

    monkeypatch.setattr(server_app.threading, "Thread", HeldThread)
    client = TestClient(create_app(AppState(xml_path="")))
    body = _estimate_body(camera, microphone)

    assert client.post("/api/media/estimate", json=body).status_code == 202
    again = client.post("/api/media/estimate", json=body)

    assert again.status_code == 202
    assert again.json()["attached"] is True
    assert len(starts) == 1


def test_media_estimate_rejects_different_request_while_running(tmp_path, monkeypatch):
    camera, microphone = _media(tmp_path, monkeypatch)

    class HeldThread:
        def __init__(self, *, target, daemon, name):
            pass

        def start(self):
            pass

        def is_alive(self):
            return True

    monkeypatch.setattr(server_app.threading, "Thread", HeldThread)
    client = TestClient(create_app(AppState(xml_path="")))
    assert client.post("/api/media/estimate", json=_estimate_body(camera, microphone)).status_code == 202

    other = client.post("/api/media/estimate", json=_estimate_body(camera, microphone, "full"))

    assert other.status_code == 409


def test_media_estimate_recovers_when_worker_thread_died(tmp_path, monkeypatch):
    camera, microphone = _media(tmp_path, monkeypatch)
    starts = []

    class DeadThread:
        def __init__(self, *, target, daemon, name):
            pass

        def start(self):
            starts.append(1)

        def is_alive(self):
            return False

    monkeypatch.setattr(server_app.threading, "Thread", DeadThread)
    client = TestClient(create_app(AppState(xml_path="")))
    body = _estimate_body(camera, microphone)

    assert client.post("/api/media/estimate", json=body).status_code == 202
    assert client.post("/api/media/estimate", json=_estimate_body(camera, microphone, "full")).status_code == 202
    assert len(starts) == 2


def test_media_estimate_clears_running_on_base_exception(tmp_path, monkeypatch):
    camera, microphone = _media(tmp_path, monkeypatch)

    def boom(paths, **kwargs):
        raise KeyboardInterrupt("stop")

    monkeypatch.setattr(server_app.media_import, "estimate_sync", boom)

    class ImmediateThread:
        def __init__(self, *, target, daemon, name):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(server_app.threading, "Thread", ImmediateThread)
    client = TestClient(create_app(AppState(xml_path="")))
    client.post("/api/media/estimate", json=_estimate_body(camera, microphone))

    status = client.get("/api/state").json()["media_sync"]
    assert status["running"] is False
    assert status["error"] == "stop"


def test_media_estimate_second_request_during_thread_start_gets_409(tmp_path, monkeypatch):
    """Käynnistämättömän säikeen is_alive() on False. Rekisteröinnin ja
    käynnistyksen välissä tullut kilpaileva pyyntö ei saa luulla säiettä
    kuolleeksi eikä käynnistää toista arviota (Devin-arvio 2026-11-18)."""
    camera, microphone = _media(tmp_path, monkeypatch)
    import threading

    real_thread = threading.Thread
    spawned = []
    outcome = {}
    racers = []

    class RacingThread:
        def __init__(self, *, target, daemon, name):
            self.started = False
            spawned.append(self)

        def start(self):
            # Rekisteröinnin jälkeen, ennen kuin säie on käynnissä: toinen
            # pyyntö tulee eri säikeestä, kun lukko on vielä ensimmäisellä.
            if len(spawned) == 1:
                def second():
                    outcome["status"] = client.post(
                        "/api/media/estimate",
                        json=_estimate_body(camera, microphone, "full"),
                    ).status_code

                racer = real_thread(target=second)
                racers.append(racer)
                racer.start()
                racer.join(timeout=0.5)
            self.started = True

        def is_alive(self):
            return self.started

    monkeypatch.setattr(server_app.threading, "Thread", RacingThread)
    client = TestClient(create_app(AppState(xml_path="")))

    first = client.post("/api/media/estimate", json=_estimate_body(camera, microphone))

    for racer in racers:
        racer.join(timeout=5)
    assert first.status_code == 202
    assert len(spawned) == 1
    assert outcome["status"] == 409


def test_media_import_saves_sync_result_for_the_track_cards(tmp_path, monkeypatch):
    """Tuonti tallentaa arvion asetuksiin: FCPXML säilyttää vain paikat, ja
    pp 60:n testissä tulos katosi tuonnin jälkeen kokonaan näkyvistä."""
    from autoraffkat import project

    camera, microphone = _media(tmp_path, monkeypatch)
    client = TestClient(create_app(AppState(xml_path="")))

    response = client.post(
        "/api/media/import",
        json={
            "paths": [str(camera), str(microphone)],
            "shifts": {str(microphone): -31.08},
            "sync": {
                "reference": str(camera),
                "tracks": {str(microphone): {
                    "correlation": 0.77, "manual": False, "window_expanded": False,
                }},
            },
        },
    )

    assert response.status_code == 200
    saved = project.read(project.settings_path(response.json()["path"]))
    assert saved.tracks == {}  # perintä edellisestä jaksosta toimii yhä
    assert saved.media_sync == {
        "reference": str(camera),
        "tracks": {str(microphone): {
            "shift_seconds": -31.08, "correlation": 0.77,
            "manual": False, "window_expanded": False,
        }},
    }

    state = AppState(xml_path="")
    state.settings = saved
    assert server_app._track_sync_json(state, str(camera)) == {"reference": True}
    assert server_app._track_sync_json(state, str(microphone)) == {
        "shift_seconds": -31.08, "correlation": 0.77, "manual": False,
        "window_expanded": False, "reference": False, "reference_name": "camera",
    }
    assert server_app._track_sync_json(state, str(tmp_path / "other.wav")) is None


def test_media_import_without_estimate_marks_shift_manual(tmp_path, monkeypatch):
    from autoraffkat import project

    camera, microphone = _media(tmp_path, monkeypatch)
    client = TestClient(create_app(AppState(xml_path="")))

    response = client.post(
        "/api/media/import",
        json={"paths": [str(camera), str(microphone)],
              "shifts": {str(microphone): 1.5},
              "sync": {"reference": str(camera), "tracks": {}}},
    )

    saved = project.read(project.settings_path(response.json()["path"]))
    assert saved.media_sync["tracks"][str(microphone)]["manual"] is True
    assert saved.media_sync["tracks"][str(microphone)]["correlation"] is None


def test_media_sync_record_drops_broken_entries():
    from autoraffkat import project

    assert project.media_sync_from_json(None) == {}
    assert project.media_sync_from_json({"tracks": {}}) == {}
    record = project.media_sync_from_json({
        "reference": "/cam.mp4",
        "tracks": {
            "/a.wav": {"shift_seconds": "nan"},
            "/b.wav": {"shift_seconds": 2, "correlation": "x"},
            "/c.wav": "broken",
        },
    })
    assert record == {"reference": "/cam.mp4", "tracks": {"/b.wav": {
        "shift_seconds": 2.0, "correlation": None,
        "manual": False, "window_expanded": False,
    }}}
