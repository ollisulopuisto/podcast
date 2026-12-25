"""Esikatselusoitin: laajan kuvan lähdetiedosto ohjelman ajassa.

Ensimmäinen versio (2026-12-18) soittaa laajaa kuvaa sellaisenaan, ei leikkausta:
yksi tiedosto kerrallaan pysyy sujuvana, ja se riittää ohjelman alun ja lopun
löytämiseen. Palvelin kertoo laajan kuvan palat ohjelman ajassa ja kunkin
palan alun tiedoston ajassa; selain siirtyy niiden mukaan. Tiedosto annetaan
osissa (HTTP Range), jotta selain voi hypätä sen keskelle lataamatta kaikkea.

Vain aikajanan omat kuvatiedostot annetaan, ja vain avaimella: polkua ei
koskaan oteta pyynnöstä.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from fastapi import HTTPException
from fastapi.responses import FileResponse

from .. import probe
from ..i18n import t

#: Mitä kamerat ja vientiohjelmat kirjoittavat.
VIDEO_EXTENSIONS = frozenset({
    ".mov", ".mp4", ".m4v", ".mxf", ".mts", ".m2ts", ".ts", ".mkv", ".webm", ".avi",
    ".3gp", ".mpg", ".mpeg",
})

if TYPE_CHECKING:
    from .app import AppState


def wide_segments(state: AppState) -> dict:
    """``{"track", "name", "segments": [{"media", "start", "end", "file"}]}``.

    ``start``/``end`` ovat aikajanan sekunteja (samat kuin merkeillä),
    ``file`` on palan alun aika tiedoston alusta.
    """
    timeline = state.timeline
    if timeline is None:
        raise HTTPException(404, t("export.not_loaded"))
    with state.lock:
        roles = state._roles()
    key = getattr(roles, "wide_key", "")
    if not key:
        raise HTTPException(404, t("player.no_wide"))
    segments = []
    for item in timeline.track_media(key):
        if not item.has_video or not item.path:
            continue
        for p in item.placements:
            if not p.enabled or p.duration <= 0:
                continue
            segments.append({
                "media": item.key,
                "start": float(p.offset),
                "end": float(p.end),
                "file": float(p.source_at(p.offset) - item.asset_start),
            })
    if not segments:
        raise HTTPException(404, t("player.no_wide"))
    segments.sort(key=lambda s: s["start"])
    name = next((tr.name for tr in timeline.tracks if tr.key == key), key)
    return {"track": key, "name": name, "segments": segments}


def _is_video(path: str) -> bool:
    """Onko tiedosto oikeasti video, päätteestä ja sisällöstä. XML vain väittää niin."""
    return (os.path.splitext(path)[1].lower() in VIDEO_EXTENSIONS
            and "video" in probe.info(path))


def register(app, state: AppState) -> None:
    @app.get("/api/player")
    def player():
        return wide_segments(state)

    @app.get("/api/player/media/{key:path}")
    def player_media(key: str):
        timeline = state.timeline
        item = timeline.media_by_key().get(key) if timeline is not None else None
        if (item is None or not item.has_video or not item.path
                or not os.path.isfile(item.path) or not _is_video(item.path)):
            raise HTTPException(404, t("player.no_media"))
        # FileResponse vastaa Range-pyyntöön osalla (206): selain hyppää
        # tiedoston keskelle lataamatta kaikkea.
        return FileResponse(item.path)
