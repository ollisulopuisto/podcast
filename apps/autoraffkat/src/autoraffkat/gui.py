"""Natiivi työpöytäikkuna (pywebview) ja taustalla pyörivä FastAPI-palvelin."""

from __future__ import annotations

import json
import logging
import socket
import sys
import threading
import time
from typing import Any

import uvicorn

from . import native_menu, paths, system_accent
from .server.app import AppState, create_app

log = logging.getLogger("autoraffkat.gui")

#: Valikkorivin, Dockin ja ikkunan nimi. Sama merkkijono kuin specin
#: ``CFBundleName``, jotta pakattu ja lähteestä ajettu näyttävät samalta.
APP_NAME = "autoraffkat"


def find_free_port(start_port: int = 8731) -> int:
    """Etsii vapaan portin alkaen annetusta portista."""
    port = start_port
    while port < 65535:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                port += 1
    raise RuntimeError("Vapaata porttia ei löytynyt.")


class DesktopServer:
    """Taustasäikeessä pyörivä Uvicorn-palvelin."""

    def __init__(self, app: Any, host: str = "127.0.0.1", port: int = 8731):
        self.host = host
        self.port = port
        self.config = uvicorn.Config(
            app=app,
            host=host,
            port=port,
            log_level="warning",
            access_log=False,
        )
        self.server = uvicorn.Server(self.config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> None:
        self.thread.start()

    def wait_until_ready(self, timeout: float = 5.0) -> bool:
        start_time = time.time()
        while time.time() - start_time < timeout:
            if self.server.started:
                return True
            time.sleep(0.02)
        return False

    def stop(self) -> None:
        self.server.should_exit = True


def get_window_config(
    title: str = "autoraffkat", url: str = "http://127.0.0.1:8731"
) -> dict:
    """Palauttaa webview-ikkunan oletusasetukset."""
    return {
        "title": title,
        "url": url,
        "width": 1280,
        "height": 820,
        "min_size": (1024, 640),  # Selkeän pienin ikkuna
        "background_color": "#16181c",
    }


class DesktopApi:
    """JavaScriptin ja Pythonin välinen rajapinta tiedostovalintoja ja natiividialogeja varten."""

    def __init__(self, window: Any = None):
        # Alaviiva: muuten pywebview antaa ikkunan metodit sivun kutsuttaviksi.
        self._window = window

    def open_media_dialog(self) -> list[str]:
        """Avaa natiivin monivalinnan kameratiedostoille ja mikrofoneille."""
        if not self._window:
            return []
        import webview

        file_types = (
            "Media (*.mp4;*.mov;*.m4v;*.wav;*.aif;*.aiff;*.flac;*.m4a)",
            "All files (*.*)",
        )
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=True,
            file_types=file_types,
        )
        return list(result) if result else []

    def system_accent(self) -> str | None:
        """Järjestelmän korostusväri ``#rrggbb``, tai ``None`` (sivu pitää tealin)."""
        return system_accent.system_accent()

    def set_native_menu(self, spec: Any) -> bool:
        """Sivun valikko macOS-valikkorivinä (``native_menu``). Viimeisenä kutsunut
        ikkuna omistaa rivin; sivu kutsuu vain kohdistuksen ollessa sillä. Muualla
        kuin macOS:llä False."""
        return native_menu.install(spec, self._run_native_command)

    def _run_native_command(self, choice: dict) -> None:
        """Natiivi valikon kohta valittiin: komento ajetaan tämän ikkunan sivulla.
        Omassa säikeessään, koska ``evaluate_js`` odottaa sivua eikä saa odottaa
        pääsäikeessä."""
        window = self._window
        if window is None or not isinstance(choice, dict):
            return
        # Vain ``id`` ja ``arg`` merkkijonoina ja rajattuina: valikon speksi on jo
        # rajattu, mutta sivulle menevä komento ei saa kasvaa rajatta.
        clean: dict[str, str] = {}
        for key in ("id", "arg"):
            value = choice.get(key)
            if isinstance(value, str):
                clean[key] = value[: native_menu.MAX_LABEL]
        if "id" not in clean:
            return
        run = "window.__autoraffkatNativeRun"
        script = f"{run} && {run}({json.dumps(clean)})"

        def go() -> None:
            try:
                window.evaluate_js(script)
            except Exception as e:  # ikkuna on voinut sulkeutua
                log.debug("natiivin valikon komento: %s", e)

        threading.Thread(target=go, daemon=True).start()

    def open_file_dialog(self) -> str | None:
        """Avaa natiivin tiedostonvalintadialogin."""
        if not self._window:
            return None
        import webview

        file_types = ("FCPXML (*.fcpxml;*.fcpxmld;*.xml)", "All files (*.*)")
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=False,
            file_types=file_types,
        )
        if result and len(result) > 0:
            return result[0]
        return None


PROJECT_DROP_SUFFIXES = (".fcpxml", ".fcpxmld")


def classify_drop(event: dict) -> dict:
    """Sorts a native drop event: ``{"media": [...], "project": str | None,
    "unsupported": [names]}``.

    pywebview's native layer resolves each dropped file to its true path
    (``pywebviewFullPath``). The resolved path, not the event's name, decides
    the kind. Any file ffprobe can read is media, so only the project suffixes
    are special; the media inspection reports files that are not media. A file
    without a resolved path is named in ``unsupported``, never guessed at.
    """
    files = ((event or {}).get("dataTransfer") or {}).get("files") or []
    media: list[str] = []
    project: str | None = None
    unsupported: list[str] = []
    for entry in files:
        path = entry.get("pywebviewFullPath")
        if not path:
            unsupported.append(str(entry.get("name") or "?"))
        elif str(path).lower().endswith(PROJECT_DROP_SUFFIXES):
            project = project or str(path)
        else:
            media.append(str(path))
    return {"media": media, "project": project, "unsupported": unsupported}


def forward_drop(event: dict, evaluate_js) -> None:
    """Hands the sorted drop to the page."""
    plan = classify_drop(event)
    if not (plan["media"] or plan["project"] or plan["unsupported"]):
        return
    evaluate_js(
        "window.__autoraffkatDropped && "
        f"window.__autoraffkatDropped({json.dumps(plan)})"
    )


def register_drop(window) -> None:
    """Lets files dropped anywhere on the window open as media or a project.

    Registered through pywebview's DOM API because only those handlers receive
    the real path. pywebview serialises the whole event, DOM nodes and their
    subtrees included: on ``body`` one dragover cost 323 ms (3.4 MB, measured
    2026-12-04), and a drop waited behind a queue of them. So the handler sits
    on an empty element, and the page forwards only the file names to it
    (app.js), which also prevents the dragover default itself.
    """
    from webview.dom import DOMEventHandler

    def on_drop(event: dict) -> None:
        forward_drop(event, window.evaluate_js)

    window.dom.get_element("#drop-bridge").on("drop", DOMEventHandler(on_drop))


def _after_start(window) -> None:
    """Ikkunan latauduttua: pudotukset ja Sparkle-päivittäjä (vain pakattuna macOS:llä)."""
    register_drop(window)
    from . import updates

    updates.start()


def name_the_app(name: str) -> bool:
    """Valikkorivin ja Dockin nimi. ``False`` jos ei ole macOS tai ei onnistu.

    Nimi ei tule ikkunan otsikosta vaan **pääpaketin** ``CFBundleName``ista.
    Pakattuna se on specin asettama; lähteestä ajettuna pääpaketti on
    Python.frameworkin oma, ja valikkorivissä lukee «Python». Sanakirja on
    elävä olio eikä kopio, joten siihen kirjoittaminen riittää — tämä on
    tehtävä ennen kuin ``webview.start`` rakentaa valikon, koska sen
    jälkeen nimi on jo luettu.
    """
    if sys.platform != "darwin":
        return False
    try:
        from Foundation import NSBundle

        bundle = NSBundle.mainBundle()
        info = bundle.localizedInfoDictionary() or bundle.infoDictionary()
        if info is None:
            return False
        info["CFBundleName"] = name
    except (ImportError, AttributeError, TypeError):
        return False
    return True


def launch_gui(
    xml_path: str | None = None,
    host: str = "127.0.0.1",
    port: int = 8731,
    debug: bool = False,
) -> None:
    """Käynnistää taustapalvelimen ja natiivin työpöytäikkunan."""
    import webview

    state = AppState(xml_path=xml_path)
    if xml_path:
        state.load()

    app = create_app(state, host=host)
    free_port = find_free_port(port)
    server = DesktopServer(app, host=host, port=free_port)
    server.start()

    if not server.wait_until_ready(timeout=10.0):
        server.stop()
        raise RuntimeError("Palvelimen käynnistys aikakatkaistiin.")

    api = DesktopApi()
    config = get_window_config(title=APP_NAME, url=server.url)
    name_the_app(APP_NAME)

    window = webview.create_window(
        title=config["title"],
        url=config["url"],
        width=config["width"],
        height=config["height"],
        min_size=config["min_size"],
        background_color=config["background_color"],
        js_api=api,
    )
    api._window = window

    def on_closed():
        server.stop()

    window.events.closed += on_closed

    icon_path = paths.get_app_icon_path()
    icon_str = str(icon_path) if icon_path else None

    if sys.platform == "darwin" and icon_str:
        try:
            import AppKit

            ns_img = AppKit.NSImage.alloc().initByReferencingFile_(icon_str)
            if ns_img and ns_img.isValid():
                AppKit.NSApplication.sharedApplication().setApplicationIconImage_(
                    ns_img
                )
        except Exception:
            pass

    try:
        # webview.start estää kunnes ikkuna suljetaan
        # DOM-API odottaa ikkunan latautumista, joten pudotuskäsittelijät
        # rekisteröidään vasta käynnistyksen jälkeen: ennen startia kutsu
        # kaatoi sovelluksen («Main window failed to start»).
        webview.start(_after_start, window, debug=debug, icon=icon_str)
    finally:
        server.stop()
        server.thread.join(timeout=2.0)
