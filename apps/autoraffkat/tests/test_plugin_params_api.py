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
    client = TestClient(create_app(AppState(xml_path="")))

    response = client.get("/api/plugin-params", params={"path": "/x.vst3"})

    assert response.status_code == 200
    assert response.json() == {"params": [{"name": "mix"}], "total": 1}


def test_a_plugin_that_fails_to_load_is_cleared_from_the_project(monkeypatch):
    # Rikkinäinen liitännäinen jäi tallennettuun projektiin, ja sovellus
    # kaatui tai virhe toistui joka avauksella.
    from speechmix import chain, editor

    def crashed(path):
        raise chain.ChainError("The plug-in crashed while loading: DX7 V (SIGSEGV).")

    monkeypatch.setattr(editor, "probe_specs", crashed)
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
    state = AppState(xml_path="")
    state.settings.audio.plugin_path = "/chosen.vst3"
    client = TestClient(create_app(state))

    response = client.get("/api/plugin-params", params={"path": "/other.vst3"})

    assert response.status_code == 400
    assert state.settings.audio.plugin_path == "/chosen.vst3"
