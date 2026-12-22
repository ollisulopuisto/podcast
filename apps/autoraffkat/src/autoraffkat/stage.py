"""Gallerian taustakuva: tiedoston tarkistus ennen vientiä.

Tausta on käyttäjän oma kuva (jakson nimi, logo), jonka päällä ihmiset
näytetään pienempinä paneeleina: etäjakson korvike paikan esittelevälle
laajalle. Paneelien paikat ovat ``layout.stage_panels``issa, Final Cut
-muoto ``finalcut/write.py``ssä ja piirto ``render.Shot.backdrop``issa.
"""

from __future__ import annotations

import os
import subprocess

from . import probe
from .layout import Stage

# Muodot jotka sekä Final Cut että ffmpeg lukevat stillinä. Video tai HEIC
# olisi hyväksytty valinta joka hajoaa vasta toisessa ohjelmassa.
EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".tif", ".tiff"})

# Alfan pienin arvo joka on vielä «peittävä»: reunanpehmennys tai pyöristys
# saa jäädä muutaman askeleen vajaaksi.
OPAQUE = 250


def _opaque(path: str) -> bool:
    """Peittääkö kuva koko alansa. Pelkkä alfakanava ei ole vika: moni
    piirto-ohjelma vie sellaisen aina, täytenä."""
    from speechmix.binaries import get_binary_path

    try:
        done = subprocess.run(
            [get_binary_path("ffmpeg"), "-nostdin", "-v", "error", "-i", path,
             "-vf", "format=rgba,alphaextract", "-frames:v", "1",
             "-f", "rawvideo", "-pix_fmt", "gray", "-"],
            capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0 and bool(done.stdout) and min(done.stdout) >= OPAQUE


def load(path: str, title_room: bool) -> tuple[Stage | None, str]:
    """``(tausta, "")`` tai ``(None, syy)``: missing, format tai transparent.

    Läpikuultava kuva hylätään, koska Final Cutissa sen läpi näkyisi alla
    oleva lähikuva ja renderöidyssä videossa musta: sama vienti kahtena.
    """
    if not os.path.isfile(path):
        return None, "missing"
    video = probe.info(path).get("video") or {}
    if (os.path.splitext(path)[1].lower() not in EXTENSIONS
            or not video.get("width") or not video.get("height")):
        return None, "format"
    if not _opaque(path):
        return None, "transparent"
    return Stage(path, int(video["width"]), int(video["height"]), title_room), ""
