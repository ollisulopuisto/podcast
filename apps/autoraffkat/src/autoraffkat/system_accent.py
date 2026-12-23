"""Järjestelmäasetuksissa valittu korostusväri sivulle (Selkeä: korostus on järjestelmän).

``static/accent.js`` johtaa siitä tokenit. CSS:n ``AccentColor``iin ei luoteta: se
kertooko verkkonäkymä käyttäjän valinnan, riippuu moottorista.
"""

from __future__ import annotations

import logging
import sys
from typing import Any

log = logging.getLogger("autoraffkat.system_accent")


def system_accent(*, platform: str | None = None, appkit: Any = None) -> str | None:
    """``#rrggbb`` sRGB:nä, tai ``None`` muualla kuin macOS:llä ja virheessä. Ei heitä."""
    platform = sys.platform if platform is None else platform
    if platform != "darwin":
        return None
    try:
        if appkit is None:
            import AppKit as appkit
        colour = appkit.NSColor.controlAccentColor().colorUsingColorSpace_(
            appkit.NSColorSpace.sRGBColorSpace())
        if colour is None:
            return None
        parts = (colour.redComponent(), colour.greenComponent(), colour.blueComponent())
        return "#" + "".join(f"{round(min(1.0, max(0.0, float(c))) * 255):02x}" for c in parts)
    except Exception as e:
        log.debug("korostusväriä ei saatu: %s", e)
        return None
