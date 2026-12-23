"""Selkeän «Controls beside the content», «Names on the content» ja merkkibudjetti päänäkymässä.

Mitattu 2026-12-23 neljän puhujan 20 minuutin jaksolla: 1440×900:ssa ja 1280×800:ssa
aika-asteikko, selite ja leikkauslista jäivät ikkunan alareunan alle, eikä sivu vierinyt.
"""

import re
from pathlib import Path

from test_selkea import _contrast, _tokens

import autoraffkat

STATIC = Path(autoraffkat.__file__).parent / "server" / "static"
CSS = re.sub(r"/\*.*?\*/", "", (STATIC / "style.css").read_text(encoding="utf-8"), flags=re.S)
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
APP = (STATIC / "app.js").read_text(encoding="utf-8")


def _framed() -> str:
    """Kehys, jossa sivu ei vieri: @media-lohko sulkevaan aaltosulkeeseen asti."""
    start = CSS.index("@media (min-width: 1100px) and (min-height: 640px)")
    return CSS[start:CSS.index("\n}", start)]


def test_the_picture_gives_way_so_the_cut_list_is_always_reachable():
    framed = _framed()
    video = re.search(r"\.player video \{([^}]*)\}", framed).group(1)
    assert "flex: 1 1 0" in video and "max-height: none" in video
    assert "vh" not in video, "kiinteä osuus ikkunasta työntää listan ulos"
    # Lista ja kulman valitsin auki kuva kutistui 62 pikseliin.
    assert "min-height: 160px" in video
    # Paneeli vierii itse: <details> kääri taulukon laatikkoon, jota flex ei kutista,
    # joten rivit valuivat paneelin alareunan yli.
    cuts = re.search(r"\.cuts\[open\] \{([^}]*)\}", framed).group(1)
    assert "flex: 0 1 " in cuts and "overflow-y: auto" in cuts
    # Varalla: jos kaikki ei mahdu, vasen puoli vierii eikä katkea.
    assert re.search(r"\.stage \{[^}]*overflow-y: auto", framed)


def test_always_visible_commands_are_soft_fills_without_an_outline():
    soft = re.search(r"\n\.soft[^{]*\{([^}]*)\}", CSS).group(1)
    assert "background: var(--surface-active)" in soft and "border-color: transparent" in soft
    for name in ("render", "player-play", "mark-in", "mark-out", "history-undo", "history-redo"):
        tag = re.search(rf'<button id="{name}"[^>]*>', HTML).group(0)
        assert re.search(r'class="[^"]*\bsoft\b', tag), name


def test_controls_and_content_have_different_levels():
    assert re.search(r"\nheader \{[^}]*background: var\(--surface-raised\)", CSS)
    assert re.search(r"\.inspector > \.tab-body > \.panel \{[^}]*background: var\(--surface-raised\)", CSS)
    for theme in ("light", "dark"):
        t = _tokens(theme)
        assert t["surface-raised"] != t["surface-panel"]
        assert _contrast(t["text"], t["surface-active"]) >= 4.5, theme


def test_a_speakers_name_is_a_filled_tag_beside_the_lane_not_on_it():
    for theme in ("light", "dark"):
        t = _tokens(theme)
        for n in range(6):
            assert _contrast(t[f"track-{n}-body"], t[f"track-{n}-label"]) >= 4.5, (theme, n)
    # Nimisarake on aikajanan vieressä, ja asteikko alkaa samasta kohdasta.
    assert re.search(r"\.timeline-wrap, \.ruler \{[^}]*margin-left: var\(--lane-head\)", CSS)
    assert re.search(r"\.lane-labels \{[^}]*left: calc\(-1 \* var\(--lane-head\)\)", CSS)


def test_the_toolbar_wraps_in_the_smallest_window():
    """1024 pikselissä «Vie XML» katkesi ikkunan reunaan, kun valikot eivät ole natiiveja."""
    assert re.search(r"@media \(max-width: 1099px\) \{ header \{ flex-wrap: wrap", CSS)


def test_nothing_on_the_stage_needs_explaining():
    # Laskennan kesto on kehittäjän luku, ja aikajanan ohje oli lause joka jaksossa.
    assert "app.decision" not in APP and "range.instruction" not in HTML
    # Merkitse alku näytti aina valitulta, koska tila ei vaihtunut koskaan.
    assert "rangeMode" not in APP


def test_the_black_around_a_picture_is_black_in_both_themes():
    video = re.search(r"\n\.player video \{([^}]*)\}", CSS).group(1)
    assert "background: #000" in video
