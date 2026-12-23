"""Käynnistys: lue XML, avaa käyttöliittymä selaimeen."""

from __future__ import annotations

import argparse
import os
import sys
import threading
import webbrowser

from autoraffkat import pick
from autoraffkat.server.app import AppState, create_app


def main(argv: list[str] | None = None) -> int:
    """Lukee XML:n, käynnistää palvelimen ja avaa selaimen.

    Ilman argumenttia lähde etsitään työhakemistosta: polun kirjoittaminen on
    kitkaa työjärjestyksessä, jossa vienti on juuri tehty samaan hakemistoon.

    XML luetaan ennen palvelimen käynnistystä, jotta virheellinen tiedosto
    näkyy heti terminaalissa. Verhokäyrät lasketaan taustasäikeessä, joten
    käyttöliittymä aukeaa odottamatta ffmpegiä.
    """
    if argv is None:
        argv = sys.argv[1:]
    if argv == ["--audio-worker"]:
        from autoraffkat.audio.worker import main as audio_worker_main

        return audio_worker_main()

    if argv == ["--plugin-editor"]:
        from autoraffkat.stdio import restore_stdio
        from speechmix.editor import main as plugin_editor_main

        # Windows-paketissa (console=False) virrat ovat None: kytke ne ennen
        # kuin editori lukee tehtävänsä stdinistä.
        restore_stdio()

        return plugin_editor_main()

    if len(argv) == 2 and argv[0] == "--selftest-plugin-load":
        from autoraffkat.selftest import plugin_load

        return plugin_load(argv[1])

    if argv == ["--selftest-menus"]:
        from autoraffkat.selftest import menus

        return menus()

    if argv == ["--selftest-jit"]:
        from autoraffkat.selftest import main as selftest_main

        return selftest_main()

    argv = list(argv)
    if argv[:1] == ["render-clips"]:
        from autoraffkat.cli_clips import main as render_clips_main

        return render_clips_main(argv[1:])
    if argv[:1] == ["inspect"]:
        from autoraffkat.cli_edit import run_inspect

        return run_inspect(argv[1:])
    if argv[:1] == ["edit"]:
        from autoraffkat.cli_edit import run_edit

        return run_edit(argv[1:])

    parser = argparse.ArgumentParser(
        prog="autoraffkat",
        description="Automaattinen monikameraleikkaus: FCPXML sisään, FCPXML ulos.",
    )
    parser.add_argument(
        "xml",
        nargs="?",
        help="Final Cutista viety FCPXML tai .fcpxmld-paketti. "
        "Ilman tätä etsitään työhakemistosta.",
    )
    parser.add_argument(
        "--pick", action="store_true", help="avaa Finderin valintaikkuna"
    )
    parser.add_argument(
        "--gui", action="store_true", default=None, help="avaa natiivi työpöytäikkuna"
    )
    parser.add_argument(
        "--no-gui",
        "--headless",
        dest="gui",
        action="store_false",
        help="suorita taustapalvelimena ilman ikkunaa",
    )
    parser.add_argument(
        "--debug", action="store_true", help="ota kehitystyökalut käyttöön"
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true",
        help="äänen käsittelyn askeleet ja niiden kestot terminaaliin",
    )
    parser.add_argument("--port", type=int, default=8731)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="älä avaa selainta (vain headless-tilassa)",
    )
    args = parser.parse_args(argv)
    if args.verbose:
        # Ympäristön kautta, jotta se kulkee myös käsittelyn lapsiprosessiin.
        os.environ["SPEECHMIX_VERBOSE"] = "1"
        from speechmix import log

        log.enable()

    # Oletustila: jos ajetaan pakattuna sovelluksena (.app / .exe) tai annettu --gui
    is_frozen = getattr(sys, "frozen", False)
    use_gui = args.gui if args.gui is not None else is_frozen

    here = os.getcwd()
    chosen = None
    if args.pick:
        chosen = pick.native(here, force=True)
    elif args.xml:
        chosen = pick.resolve(args.xml)
    else:
        chosen = pick.pick(here)

    xml_path = None
    if chosen:
        xml_path = os.path.abspath(chosen)
        if not os.path.exists(xml_path):
            print(f"Tiedostoa ei löydy: {xml_path}", file=sys.stderr)
            return 1
        if not args.xml:
            print(f"Lähde: {pick.label(xml_path)}")
    elif not use_gui:
        print(
            "Ei lähdettä. Vie Final Cutista FCPXML tähän hakemistoon, "
            "anna polku argumenttina tai valitse ikkunasta: "
            "autoraffkat --pick",
            file=sys.stderr,
        )
        return 1

    if use_gui:
        from autoraffkat.gui import launch_gui

        launch_gui(xml_path=xml_path, host=args.host, port=args.port, debug=args.debug)
        return 0

    state = AppState(xml_path=xml_path)
    state.load()
    if state.load_error:
        print(state.load_error, file=sys.stderr)
        # Käyttöliittymä avataan silti, jotta virhe näkyy ja XML:n voi vaihtaa.

    app = create_app(state, host=args.host)
    url = f"http://{args.host}:{args.port}/"
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    print(f"autoraffkat: {url}")

    import uvicorn

    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
