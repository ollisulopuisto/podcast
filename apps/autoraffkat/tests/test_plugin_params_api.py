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
