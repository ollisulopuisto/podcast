"""Insertit nykyiseen leikkaukseen: ankkuri, suunnitelma, ruudut ja renderin päällekuvat.

Puhdas kerros ``overlays``in ja palvelimen välissä. Monikamerassa leikkaus on
yhtenäinen aikajana, joten ankkurin «lähde» on aikajanan oma aika: ankkuri
pysyy paikallaan kun leikkausta muutetaan, ja katoaa vain jos hetki leikataan pois.
"""

from __future__ import annotations

import os
from fractions import Fraction

from . import overlays, render

SEGMENT_FILE = "timeline"


def plan_segments(segments, range_start: float) -> list[overlays.Segment]:
    """Päätöksen leikkaus ohjelma-ajaksi; ``file_start`` on aikajanan hetki."""
    out = []
    for s in segments:
        start, end = float(s.start), float(s.end)
        if end <= range_start:
            continue
        out.append(
            overlays.Segment(start - range_start, end - range_start, SEGMENT_FILE,
                             file_start=start)
        )
    return out


def anchor_for(segs: list[overlays.Segment], program_time: float,
               _range_start: float = 0.0) -> tuple[str, float] | None:
    """Ohjelma-aika -> (tiedosto, aikajanan hetki), tai None jos kohta on leikattu pois."""
    for seg in segs:
        if seg.start <= program_time < seg.end:
            return (SEGMENT_FILE, seg.file_start + (program_time - seg.start))
    return None


def build_plan(inserts, segments, range_start: float, range_end: float,
               cards, horizontal: bool, settings=None) -> overlays.Plan:
    """Kaikki insertit nykyiseen leikkaukseen. ``cards`` on aikajanan sekunteina."""
    segs = plan_segments(segments, range_start)
    length = range_end - range_start
    cuts = sorted({b for s in segs for b in (s.start, s.end) if 0 < b < length})
    shifted = [(a - range_start, b - range_start) for a, b in cards]
    return overlays.plan_inserts(
        list(inserts), segs, cuts, settings or overlays.SnapSettings(),
        0.0, length, shifted, "horizontal" if horizontal else "vertical",
    )


def to_placements(plan: overlays.Plan, inserts, infos: dict,
                  frame_duration) -> list[overlays.Placement]:
    """Sekunnit ruuduiksi, tiedoston koko ja kesto mukaan."""
    fd = float(Fraction(frame_duration))
    by_id = {i.id: i for i in inserts}
    out = []
    for r in plan.spans:
        if r.id not in by_id:
            continue
        info = infos.get(r.path) or {}
        video = info.get("video") or {}
        start = int(round(r.span.start / fd))
        end = max(start + 1, int(round(r.span.end / fd)))
        out.append(overlays.Placement(
            id=r.id, kind=r.kind, path=r.path, start=start, end=end,
            width=int(video.get("width") or 0), height=int(video.get("height") or 0),
            source_seconds=(0.0 if r.kind == overlays.KIND_IMAGE
                            else float(info.get("duration") or 0.0)),
            fade_in=r.fade[0], fade_out=r.fade[1],
            name=os.path.basename(r.path),
        ))
    return out


def to_overlays(placements) -> list[render.Overlay]:
    return [
        render.Overlay(p.start, p.end, p.path, still=p.still,
                       fade_in=p.fade_in, fade_out=p.fade_out)
        for p in placements
    ]


def rows(inserts, plan: overlays.Plan) -> list[dict]:
    """Käyttöliittymän lista: asetukset + suunnitelman tila."""
    report = {e.id: e for e in plan.report}
    out = []
    for ins in inserts:
        e = report.get(ins.id)
        out.append({
            "id": ins.id, "kind": ins.kind, "path": ins.path,
            "time": ins.hint_time, "duration": ins.duration,
            "status": e.status if e else overlays.STATUS_NO_LONGER_MATCHES,
            "start": e.start if e else None, "end": e.end if e else None,
            "note": e.note if e else "",
        })
    return out
