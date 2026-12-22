"""Trailerin kolmikaistainen FCPXML.

Yksi trailer, pilkottu paloihin (``trailer.py``), kirjoitetaan kolmeen kaistaan
joilla on samat rajat ja sama tahti:

* **spine**: koko ruudun 9:16-rajaus (1080×1920), mukana trailerin ääni.
* **kaista 1**: yläpuolikas, 1080×960 ylhäällä, oletuksena päällä.
* **kaista 2**: alapuolikas, 1080×960 alhaalla, oletuksena pois päältä.

Puolikkaat ovat samankokoiset ja samoin kehystetyt, joten oma kuva voi
istua paikallaan kun Olli vaihtaa kaistaa Final Cutissa (Clip › Disable).
Kaistoilla ei ole omaa ääntä (``srcEnable="video"``): ääni soi yhdeltä
klipiltä, ei kolmelta. Ääntä ei vaimenneta; se on käyttäjän työtä.

Rajaus, konformi ja siirto ovat samat jotka pystyviennin pinon paneelit
kirjoittavat (``layout.fcp_panel``, ``write._panel_lines``): sama laskenta,
yksi paikka.
"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from xml.sax.saxutils import quoteattr

from .. import layout as screen_layout
from ..i18n import t
from ..model import MediaItem
from ..timeline import format_time, frames_str, to_frames
from ..trailer import TrailerSource
from ..trailer import window as crop_window
from .write import (
    DIALECT_FCP,
    DIALECT_RESOLVE,
    DIALECTS,
    RESOLVE_VERSION,
    WriteError,
    _asset_lines,
    _Formats,
    _number,
    _panel_compound,
    _panel_lines,
    file_url,
)

LANES = ("top", "bottom", "none")
LAYOUTS = ("halves", "wide")


def _quantize(pieces, frame_duration: Fraction, total_frames: int):
    """Palat kehysrajoiksi ``(alku, loppu)``: tiiviisti, kasvavasti, ei aukkoja."""
    edges = [0]
    for start, _end in pieces[1:]:
        f = min(max(to_frames(start, frame_duration), edges[-1]), total_frames)
        edges.append(f)
    edges.append(min(to_frames(pieces[-1][1], frame_duration), total_frames))
    out = []
    for index, a in enumerate(edges[:-1]):
        b = edges[index + 1]
        if b > a:
            out.append((index, a, b))
    return out


def _panel_for(kind: str, layout: str = "halves") -> screen_layout.Panel:
    if kind == "full":
        return screen_layout.Panel(0, 0, screen_layout.PROJECT_W,
                                   screen_layout.PROJECT_H)
    if layout == "wide":
        panels = screen_layout.panels(
            screen_layout.LAYOUT_WIDE_TOP if kind == "top" else screen_layout.LAYOUT_WIDE_BOTTOM)
        return panels.wide
    return screen_layout.stack_panel(1 if kind == "top" else -1)


# Puolikas peittää paneelinsa TÄSMÄLLEEN: tasainen skaala 960/1080 ≈
# 0,888889, ei yli menevää zoomia (käyttäjän 50/50-käsikorjauksen
# varmistama jakoviva 2026-11-20).


def _lane_lines(kind: str, src: TrailerSource, x: float, indent: str) -> list[str]:
    panel = _panel_for(kind)
    win = crop_window(src.width, src.height, panel.w, panel.h, x, area=src.area)
    return _panel_lines(
        screen_layout.fcp_panel(panel, win, src.width, src.height, area=src.area),
        indent)


def _panel_inner_lines(src: TrailerSource, x: float, indent: str, layout: str) -> list[str]:
    """Paneelin muunto oman kokoisessa yhdistelmässä: 960 tai 608 px korkea."""
    panel = _panel_for("top", layout)  # molemmat puolikkaat ovat saman kokoiset
    win = crop_window(src.width, src.height, panel.w, panel.h, x, area=src.area)
    inner = screen_layout.fcp_panel(
        screen_layout.Panel(0, 0, panel.w, panel.h), win,
        src.width, src.height, project_w=panel.w, project_h=panel.h, area=src.area)
    return _panel_lines(inner, indent)


def build_trailer_fcpxml(
    src: TrailerSource,
    pieces: list[tuple[float, float]],
    xs: list[float],
    project_name: str,
    *,
    xs_panel: list[float] | None = None,
    areas: list[tuple[int, int, int, int] | None] | None = None,
    layout: str = "halves",
    enabled_lane: str = "top",
    dialect: str = DIALECT_FCP,
    version: str = "1.10",
) -> str:
    """FCPXML-merkkijono. ``layout`` on ``halves`` (vanha) tai ``wide``.

    ``xs`` on kohteen vaakapaikka (0–1) palaa kohden.

    ``xs_panel`` on puolikaspaneelin oma kehys (9:16-ikkuna voi näyttää
    eri kohdan kuin leveä paneeli); ilman sitä paneeli seuraa ``xs``:ää.

    ``areas`` on kuva-ala palaa kohden (``None`` = koko ruutu); ilman listaa
    jokainen pala käyttää lähteen alaa.
    """
    if dialect not in DIALECTS:
        raise WriteError(t("trailer.err.dialect", value=dialect))
    if layout not in LAYOUTS:
        raise WriteError(t("trailer.bad_choice"))
    if enabled_lane not in LANES:
        raise WriteError(t("trailer.err.lane", value=enabled_lane))
    if not pieces or len(pieces) != len(xs):
        raise WriteError(t("trailer.err.pieces"))
    if xs_panel is not None and len(xs_panel) != len(pieces):
        raise WriteError(t("trailer.err.pieces"))
    if areas is not None and len(areas) != len(pieces):
        raise WriteError(t("trailer.err.pieces"))
    if not src.width or not src.height:
        raise WriteError(t("trailer.err.no_size", name=src.name))
    if dialect == DIALECT_RESOLVE:
        version = RESOLVE_VERSION
    fd = src.frame_duration
    total = to_frames(src.duration, fd)
    cells = _quantize(pieces, fd, total)
    if not cells:
        raise WriteError(t("trailer.err.no_cell"))

    counter = [0]

    def next_id() -> str:
        counter[0] += 1
        return f"r{counter[0]}"

    media_resources: list[str] = []

    formats = _Formats()
    seq_format = formats.get(screen_layout.PROJECT_W, screen_layout.PROJECT_H, fd, next_id)
    src_format = formats.get(src.width, src.height, fd, next_id)
    asset_id = next_id()
    item = MediaItem(
        key=src.name, name=src.name, path=src.path, src=file_url(src.path),
        asset_duration=src.duration, has_video=True, has_audio=src.has_audio,
        width=src.width, height=src.height, frame_duration=fd,
        audio_rate=src.audio_rate, audio_channels=src.audio_channels,
        placements=[], angle_ids=[])
    asset = _asset_lines(item, asset_id, src_format, dialect=dialect)
    # Liitetyt kaistat saavat oman, äänettömän assetin: Final Cut soittaa
    # äänellisen asset-clipin äänen vaikka srcEnable="video", ja päällä oleva
    # puolikas kaksinkertaistaisi spinen äänen.
    lane_asset_id = asset_id
    if src.has_audio:
        lane_asset_id = next_id()
        asset += _asset_lines(
            replace(item, name=f"{src.name} (video)", has_audio=False,
                    audio_rate=0, audio_channels=0),
            lane_asset_id, src_format, dialect=dialect)

    body: list[str] = []
    for index, a, b in cells:
        x = float(xs[index])
        framed = src if areas is None else replace(src, area=areas[index])
        x_panel = float(xs_panel[index]) if xs_panel is not None else x
        dur = frames_str(b - a, fd)
        start = frames_str(a, fd)
        label = f"{index + 1:02d}"
        attrs = [
            f'ref="{asset_id}"', f'offset="{frames_str(a, fd)}"',
            f"name={quoteattr('Full ' + label)}", f'start="{start}"',
            f'duration="{dur}"', f'format="{src_format}"', 'tcFormat="NDF"',
        ]
        body.append("            <asset-clip " + " ".join(attrs) + ">")
        body += _lane_lines("full", framed, x, "              ")
        for lane, kind in ((1, "top"), (2, "bottom")):
            on = enabled_lane == kind
            # Kaista on paneelinkokoinen yhdistelmäklippi: ilman sitä vain
            # projektin reunat leikkaavat, ja pysty- tai zoomattu lähde
            # vuotaisi saumassa toisen kaistan päälle (Devin Review #252,
            # 2026-11-20). Yhdistelmän oma paneelikehys leikkaa sauman
            # tarkasti; ulkoinen sijainti pitää paneelin paikallaan.
            media_id = next_id()
            half_format = formats.get(
                screen_layout.PROJECT_W, _panel_for(kind, layout).h, fd, next_id)
            media_resources += _panel_compound(
                media_id, kind.capitalize() + " " + label, half_format, dur,
                [f'          <asset-clip ref="{lane_asset_id}" offset="0s" '
                 f"name={quoteattr(kind.capitalize() + ' ' + label)} "
                 f'start="{start}" duration="{dur}" format="{src_format}" '
                 'tcFormat="NDF" srcEnable="video">',
                 *_panel_inner_lines(framed, x_panel, "            ", layout),
                 "          </asset-clip>"])
            # Liitetyn klipin offset on isännän omalla kellolla, joka alkaa
            # isännän startista (lähteen ajasta), ei nollasta. Nolla kasasi
            # kaikki paneelit trailerin alkuun: käyttäjän Avengers-vienti
            # 2026-12-18, jossa vain Top 01 (start 0) osui kohdalleen.
            c = [
                f'ref="{media_id}"', f'lane="{lane}"', f'offset="{start}"',
                f"name={quoteattr(kind.capitalize() + ' ' + label)}",
                f'duration="{dur}"', 'srcEnable="video"',
            ]
            if not on:
                c.append('enabled="0"')
            ax, ay = screen_layout.panel_anchor(_panel_for(kind, layout))
            body.append("              <ref-clip " + " ".join(c) + ">")
            body.append('                <adjust-conform type="none"/>')
            body.append('                <adjust-transform '
                        f'position="{_number(ax)} {_number(ay)}"/>')
            body.append("              </ref-clip>")
        body.append("            </asset-clip>")

    length = cells[-1][2]
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<!DOCTYPE fcpxml>",
        f'<fcpxml version="{version}">',
        "  <resources>",
        *formats.lines,
        *asset,
        *media_resources,
        "  </resources>",
        "  <library>",
        f"    <event name={quoteattr(project_name)}>",
        f"      <project name={quoteattr(project_name)}>",
        f'        <sequence format="{seq_format}" '
        f'duration="{frames_str(length, fd)}" '
        f'tcStart="{format_time(Fraction(0))}" tcFormat="NDF" '
        'audioLayout="stereo" audioRate="48k">',
        "          <spine>",
        *body,
        "          </spine>",
        "        </sequence>",
        "      </project>",
        "    </event>",
        "  </library>",
        "</fcpxml>",
    ]
    return "\n".join(out) + "\n"
