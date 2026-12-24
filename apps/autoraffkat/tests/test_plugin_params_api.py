"""Liitännäisen valinta ei lataa liitännäistä sovelluksen omassa prosessissa."""

from fastapi.testclient import TestClient

from autoraffkat.server.app import AppState, create_app


def test_plugin_params_are_queried_in_a_child_process(monkeypatch):
    # Natiivi kaatuminen liitännäisessä (DX7 V, SIGSEGV) ei saa viedä
    # sovellusta mukanaan.
    from speechmix import chain, editor

    def in_process(path):
        raise AssertionError("plugin must not be loaded in the app process")

    monkeypatch.setattr(chain, "parameter_specs", in_process)
    monkeypatch.setattr(editor, "probe_specs", lambda path: ([{"name": "mix"}], 1))
    monkeypatch.setattr(chain, "PLUGIN_DIRS", ("/plugins",))
    client = TestClient(create_app(AppState(xml_path="")))

    response = client.get("/api/plugin-params", params={"path": "/plugins/x.vst3"})

    assert response.status_code == 200
    assert response.json() == {"params": [{"name": "mix"}], "total": 1}


def test_a_plugin_that_fails_to_load_is_cleared_from_the_project(monkeypatch):
    # Rikkinäinen liitännäinen jäi tallennettuun projektiin, ja sovellus
    # kaatui tai virhe toistui joka avauksella.
    from speechmix import chain, editor

    def crashed(path):
        raise chain.ChainError("The plug-in crashed while loading: DX7 V (SIGSEGV).")

    monkeypatch.setattr(editor, "probe_specs", crashed)
    monkeypatch.setattr(chain, "PLUGIN_DIRS", ("/Library/Audio/Plug-Ins/VST3",))
    state = AppState(xml_path="")
    state.settings.audio.plugin_path = "/Library/Audio/Plug-Ins/VST3/DX7 V.vst3"
    state.settings.audio.plugin_state = "c3RhdGU="
    state.settings.audio.plugin_params = {"mix": 50.0}
    client = TestClient(create_app(state))

    response = client.get(
        "/api/plugin-params", params={"path": state.settings.audio.plugin_path}
    )

    assert response.status_code == 400
    assert "crashed" in response.json()["detail"]
    assert state.settings.audio.plugin_path == ""
    assert state.settings.audio.plugin_state == ""
    assert state.settings.audio.plugin_params == {}


def test_a_failing_query_for_another_path_keeps_the_chosen_plugin(monkeypatch):
    """Verrokki: vain valittu liitännäinen tyhjennetään, ei jokaista kyselyä."""
    from speechmix import chain, editor

    def failing(path):
        raise chain.ChainError("nope")

    monkeypatch.setattr(editor, "probe_specs", failing)
    monkeypatch.setattr(chain, "PLUGIN_DIRS", ("/plugins",))
    state = AppState(xml_path="")
    state.settings.audio.plugin_path = "/plugins/chosen.vst3"
    client = TestClient(create_app(state))

    response = client.get("/api/plugin-params", params={"path": "/plugins/other.vst3"})

    assert response.status_code == 400
    assert state.settings.audio.plugin_path == "/plugins/chosen.vst3"


def _outside(tmp_path, monkeypatch):
    """Liitännäinen joka ei ole liitännäiskansiossa, ja kirja siitä ladattiinko se."""
    from speechmix import chain, editor

    folder = tmp_path / "VST3"
    folder.mkdir()
    evil = tmp_path / "Downloads" / "Evil.vst3"
    evil.mkdir(parents=True)
    loaded = []
    monkeypatch.setattr(chain, "PLUGIN_DIRS", (str(folder),))
    monkeypatch.setattr(editor, "probe_specs", lambda p: (loaded.append(p), ([], 0))[1])
    monkeypatch.setattr(editor, "open_editor", lambda p, *_a: loaded.append(p))
    monkeypatch.setattr(chain, "load_pool", lambda p, *_a: loaded.append(p))
    return evil, loaded


def test_a_plugin_outside_the_plugin_folders_is_not_loaded(tmp_path, monkeypatch):
    evil, loaded = _outside(tmp_path, monkeypatch)
    client = TestClient(create_app(AppState(xml_path="")))
    response = client.get("/api/plugin-params", params={"path": str(evil)})
    assert response.status_code == 400
    assert loaded == []


def test_a_project_cannot_bring_its_own_plugin(tmp_path, monkeypatch, fixture_dir):
    # Asetustiedosto kulkee projektin mukana, joten polku voi olla vieraan antama.
    from autoraffkat.analysis import resolve_roles
    from autoraffkat.audio import mix
    from autoraffkat.finalcut.read import read_fcpxml
    from autoraffkat.model import ROLE_MIC, AudioSettings, TrackConfig

    evil, loaded = _outside(tmp_path, monkeypatch)
    state = AppState(xml_path="")
    state.settings.audio.plugin_path = str(evil)
    response = TestClient(create_app(state)).post("/api/plugin-editor")
    assert response.status_code == 400

    timeline = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    roles = resolve_roles(
        timeline, {"host Track1": TrackConfig(role=ROLE_MIC, speaker="Host")})
    monkeypatch.setattr(mix, "is_fresh", lambda *_a: False)
    result = mix.process(
        timeline, roles, AudioSettings(enabled=True, plugin_path=str(evil)))
    assert loaded == []
    said = " ".join(n for notes in result.notes.values() for n in notes)
    assert "Evil.vst3" in said


def test_a_page_on_another_site_cannot_link_to_the_api():
    client = TestClient(create_app(AppState(xml_path="")))
    headers = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "no-cors"}
    assert client.get("/api/state", headers=headers).status_code == 403
