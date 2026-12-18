"""Sparkle-päivitykset pakatussa macOS-sovelluksessa.

Kehys on ``Contents/Frameworks/Sparkle.framework`` (``scripts/sparkle.py``
upottaa sen), ja syöte ja julkinen avain ovat ``Info.plist``issä
(``autoraffkat.spec``). Sparkle tarkistaa päivitykset itse kerran päivässä;
sovellusvalikkoon tulee lisäksi «Tarkista päivitykset…».

Lähteestä ajettuna, Windowsissa tai ilman julkista avainta tämä ei tee mitään:
allekirjoittamatonta päivitystä ei saa voida asentaa. Virhe ei koskaan pysäytä
sovellusta.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

log = logging.getLogger(__name__)

#: Julkaisuworkflow kirjoittaa tähän jokaisen tagatun julkaisun jälkeen.
FEED_URL = ("https://github.com/ollisulopuisto/podcast/releases/download/"
            "autoraffkat-updates/appcast.xml")

#: Pidetään elossa: valikon kohta viittaa siihen heikosti.
_controller = None


def framework_path(executable: str | None = None) -> Path | None:
    """``Contents/Frameworks/Sparkle.framework`` suoritettavan vierestä, jos on."""
    exe = Path(executable or sys.executable).resolve()
    candidate = exe.parent.parent / "Frameworks" / "Sparkle.framework"
    return candidate if candidate.is_dir() else None


def _info() -> dict:
    from Foundation import NSBundle

    return dict(NSBundle.mainBundle().infoDictionary() or {})


def _load(path: Path) -> None:
    import objc

    objc.loadBundle("Sparkle", globals(), bundle_path=str(path))


def _make_controller():
    import objc

    cls = objc.lookUpClass("SPUStandardUpdaterController")
    return cls.alloc().initWithStartingUpdater_updaterDelegate_userDriverDelegate_(
        True, None, None)


def _add_menu_item(controller) -> None:
    """«Tarkista päivitykset…» sovellusvalikkoon «Tietoja»-kohdan alle."""
    import AppKit

    from .i18n import t

    main = AppKit.NSApplication.sharedApplication().mainMenu()
    app_menu = main.itemAtIndex_(0).submenu() if main and main.numberOfItems() else None
    if app_menu is None:
        return
    item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
        t("updates.check"), "checkForUpdates:", "")
    item.setTarget_(controller)
    app_menu.insertItem_atIndex_(item, min(1, app_menu.numberOfItems()))


def _main_thread(fn) -> None:
    from PyObjCTools import AppHelper

    AppHelper.callAfter(fn)


def start(*, platform: str | None = None, frozen: bool | None = None,
          framework: Path | bool | None = False, info: dict | None = None,
          load=_load, make_controller=_make_controller, add_menu_item=_add_menu_item,
          main_thread=_main_thread) -> bool:
    """Käynnistää Sparklen pääsäikeessä. True kun se on jo käynnissä paluuhetkellä.

    Oikeassa sovelluksessa käynnistys jää pääsäikeen jonoon ja tulos kirjataan
    lokiin; oletuksista poikkeavat parametrit ovat testejä varten.
    """
    global _controller
    platform = sys.platform if platform is None else platform
    frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    if platform != "darwin" or not frozen or _controller is not None:
        return False
    if framework is False:
        framework = framework_path()
    if framework is None:
        log.info("Sparkle.framework puuttuu paketista: päivitykset eivät ole käytössä.")
        return False
    try:
        info = _info() if info is None else info
    except Exception as e:
        log.warning("Info.plistiä ei voi lukea: %s", e)
        return False
    if not info.get("SUPublicEDKey") or not info.get("SUFeedURL"):
        log.info("SUPublicEDKey tai SUFeedURL puuttuu: päivitykset eivät ole käytössä.")
        return False
    started = {"ok": False}

    def go() -> None:
        global _controller
        try:
            load(framework)
            controller = make_controller()
            _controller = controller
            add_menu_item(controller)
            started["ok"] = True
        except Exception as e:
            log.warning("Sparkle ei käynnistynyt: %s", e)

    main_thread(go)
    return started["ok"] or _controller is not None
