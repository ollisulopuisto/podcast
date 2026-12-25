"""GUI-ikkunan ja taustapalvelimen elinkaaritestit."""

import socket
from unittest.mock import MagicMock

from autoraffkat import gui
from autoraffkat.server.app import AppState, create_app


def test_find_free_port_standard():
    """Vapaa portti löytyy ja on kelvollinen porttinumero."""
    port = gui.find_free_port(8731)
    assert 1024 <= port <= 65535


def test_find_free_port_fallback():
    """Jos oletusportti on varattu, etsitään seuraava vapaa portti."""
    # Varataan portti väliaikaisesti
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        occupied_port = s.getsockname()[1]

        next_port = gui.find_free_port(occupied_port)
        assert next_port != occupied_port
        assert next_port > occupied_port


def test_desktop_server_lifecycle(scratch_xml):
    """Taustapalvelin käynnistyy säikeessä ja sammuu siististi pyydettäessä."""
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    app = create_app(state)

    port = gui.find_free_port(9876)
    server = gui.DesktopServer(app, host="127.0.0.1", port=port)
    server.start()

    try:
        # Odotetaan että palvelin vastaa
        assert server.wait_until_ready(timeout=5.0)
        assert server.url == f"http://127.0.0.1:{port}"
    finally:
        server.stop()
        server.thread.join(timeout=5.0)
        assert not server.thread.is_alive()


def test_window_config():
    """Ikkunan konfiguraatiossa on oikeat oletusmitat ja otsikko."""
    config = gui.get_window_config(title="autoraffkat", url="http://127.0.0.1:8731")
    assert config["title"] == "autoraffkat"
    assert config["url"] == "http://127.0.0.1:8731"
    assert config["width"] >= 960
    assert config["height"] >= 600
    assert config["min_size"] == (1024, 640)


def test_launch_gui_passes_icon(monkeypatch, tmp_path):
    """launch_gui välittää sovelluksen kuvakkeen pywebview'lle."""
    import webview

    fake_icon = tmp_path / "custom_icon.icns"
    fake_icon.touch()

    started_kwargs = {}

    def fake_start(*args, **kwargs):
        started_kwargs.update(kwargs)

    mock_win = MagicMock()
    monkeypatch.setattr(gui.paths, "get_app_icon_path", lambda: fake_icon)
    monkeypatch.setattr(webview, "create_window", lambda *a, **kw: mock_win)
    monkeypatch.setattr(webview, "start", fake_start)
    monkeypatch.setattr(
        gui.DesktopServer, "wait_until_ready", lambda self, timeout=5.0: True
    )
    monkeypatch.setattr(gui.DesktopServer, "stop", lambda self: None)

    gui.launch_gui()

    assert started_kwargs.get("icon") == str(fake_icon)


def test_app_name_replaces_python_in_the_menu_bar():
    """Valikkorivissä luki «Python», ei ohjelman nimeä.

    Pakattuna nimi tulee ``CFBundleName``ista, jonka spec asettaa. Ajettuna
    lähteestä pääpaketti on Python.frameworkin oma, ja macOS ottaa nimen
    siitä — nimi on siis väärä juuri siinä ajotavassa jota kehitys käyttää
    ja jota kukaan ei katso pakkaamisen jälkeen.
    """
    import sys

    if sys.platform != "darwin":
        import pytest

        pytest.skip("valikkorivin nimi on macOS:n asia")

    from Foundation import NSBundle

    assert gui.name_the_app("autoraffkat") is True
    info = NSBundle.mainBundle().localizedInfoDictionary() or (
        NSBundle.mainBundle().infoDictionary()
    )
    assert info["CFBundleName"] == "autoraffkat"


def test_file_dialog_uses_the_current_pywebview_constant():
    """``OPEN_DIALOG`` on vanhentunut ja tulosti varoituksen joka avauksella.

    Arvo on sama luku (10), joten tarkistetaan tyyppi: vanha vakio palauttaa
    pelkän ``int``in, uusi on ``FileDialog``-luettelon jäsen.
    """
    import webview

    from autoraffkat.gui import DesktopApi

    seen = []

    class Window:
        def create_file_dialog(self, dialog_type, **kwargs):
            seen.append(dialog_type)
            return ["/tmp/x.fcpxml"]

    assert DesktopApi(Window()).open_file_dialog() == "/tmp/x.fcpxml"
    assert seen[0] is webview.FileDialog.OPEN


def test_desktop_media_picker_allows_multiple_files():
    """Lähdetuonti saa valita kamerat ja mikrofonit samassa dialogissa."""
    window = MagicMock()
    window.create_file_dialog.return_value = ["/media/camera.mp4", "/media/mic.wav"]
    selected = gui.DesktopApi(window).open_media_dialog()

    assert selected == ["/media/camera.mp4", "/media/mic.wav"]
    _, options = window.create_file_dialog.call_args
    assert options["allow_multiple"] is True
    assert options["file_types"]


def test_the_page_sees_only_the_calls_meant_for_it():
    """pywebview antaa sivulle jokaisen jäsenen, jonka nimi ei ala alaviivalla."""
    from types import SimpleNamespace

    from autoraffkat.gui import DesktopApi

    api = DesktopApi(SimpleNamespace(load_url=lambda _url: None))
    seen = {name for name in dir(api) if not name.startswith("_")}
    assert seen == {"open_file_dialog", "open_media_dialog", "set_native_menu",
                    "system_accent"}
