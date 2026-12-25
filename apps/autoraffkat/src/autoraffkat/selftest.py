"""Pakatun sovelluksen JIT-savutesti: ``autoraffkat --selftest-jit``.

Ääniketju kääntää silmukkansa numballa (llvmlite), ja llvmlite varaa
suoritettavaa muistia. Hardened runtime tappaa sen (CODESIGNING, Invalid
Page), ellei allekirjoituksessa ole JIT-oikeuksia. Savutesti ajaa saman
polun pienellä datalla speechmixin julkisen rajapinnan kautta, jotta CI
huomaa kaatumisen eikä käyttäjä.
"""

from __future__ import annotations

import sys


def main() -> int:
    import numpy as np

    from speechmix import chain, meter

    rate = 48000
    audio = (np.sin(np.linspace(0, 400, rate)) * 0.5).reshape(1, -1)
    # Kompressori ja de-esser ajavat chain-kernelit, mittari meter-kernelin.
    squeezed = chain.compress(audio, rate, -20.0, 3.0, 12.0, 5.0, 50.0)
    cleaned = chain.deess(audio, rate)
    gauge = meter.IntegratedMeter(rate)
    gauge.add(audio)
    gauge.value()
    # Huippuverho lasketaan Metalilla, jos mlx on mukana. Paketti jossa oli mlx
    # ilman sen .metallib-tiedostoa kaatoi koko prosessin (SIGTRAP) eikä nostanut
    # poikkeusta, ja vasta masteroinnissa.
    peak = chain.peak_envelope(audio)
    if peak.shape != (rate,) or not 0.49 < float(peak.max()) < 0.52:
        print("selftest-jit: wrong peak envelope", file=sys.stderr)
        return 1
    if squeezed.shape != audio.shape or cleaned.shape != audio.shape:
        print("selftest-jit: unexpected output shape", file=sys.stderr)
        return 1
    print("selftest-jit: ok")
    return 0


def plugin_load(path: str) -> int:
    """``autoraffkat --selftest-plugin-load POLKU``: lataa kolmannen osapuolen
    kirjaston samalla tavalla kuin liitännäisen lataus (dlopen).

    Hardened runtimen kirjastovalidointi estää muun kuin saman tiimin tai
    Applen allekirjoittaman kirjaston latauksen. Pakattu sovellus lataa
    käyttäjän VST3/AU-liitännäiset (muiden tiimien allekirjoittamia), joten
    CI ajaa tämän allekirjoittamattomalla (ad hoc) testikirjastolla.
    """
    import ctypes

    try:
        ctypes.CDLL(path)
    except OSError as exc:
        print(f"selftest-plugin-load: failed: {exc}", file=sys.stderr)
        return 1
    print("selftest-plugin-load: ok")
    return 0


def menus() -> int:
    """``autoraffkat --selftest-menus``: valikkorivi oikealla AppKitillä ja pywebviewillä.

    Valevalikko läpäisi testit samalla kun käyttäjän rivillä oli Edit ja View kahteen
    kertaan (2026.12.18.1), joten pakattu sovellus tarkistaa rivinsä itse. Pakattuna
    myös kielet: ilman niitä Sparklen ikkuna on englanniksi.
    """
    from types import SimpleNamespace

    import AppKit
    from webview.localization import original_localization
    from webview.platforms.cocoa import BrowserView

    from . import native_menu
    from .i18n import LANGUAGES

    def problem() -> str:
        if getattr(sys, "frozen", False):
            have = {str(x) for x in AppKit.NSBundle.mainBundle().localizations()}
            if not set(LANGUAGES) <= have:
                return f"languages {sorted(have)}"
        app = AppKit.NSApplication.sharedApplication()
        main = AppKit.NSMenu.alloc().init()
        top = AppKit.NSMenuItem.alloc().init()
        top.setSubmenu_(AppKit.NSMenu.alloc().initWithTitle_("app"))
        main.addItem_(top)
        view = SimpleNamespace(localization=original_localization)
        BrowserView._add_view_menu(view, main)
        BrowserView._add_edit_menu(view, main)
        app.setMainMenu_(main)
        copy = {"kind": "item", "id": "edit.copy", "label": "C", "keys": "", "enabled": True}
        spec = [{"id": "edit", "label": "E", "items": [copy]},
                {"id": "view", "label": "V", "items": [{**copy, "id": "x"}]}]
        drawn = native_menu.install(spec, lambda _c: None, main_thread=lambda fn: fn())
        bar = [str(i.submenu().title()) for i in main.itemArray()]
        actions = [str(i.action()) for i in main.itemArray()[1].submenu().itemArray()]
        if not drawn or bar != ["app", "E", "V"] or "copy:" not in actions:
            return f"drawn {drawn}, bar {bar}, edit {actions}"
        return ""

    found = problem()
    if found:
        print(f"selftest-menus: failed: {found}", file=sys.stderr)
        return 1
    print("selftest-menus: ok")
    return 0
