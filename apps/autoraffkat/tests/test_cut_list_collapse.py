"""Leikkauslista kokoontaitettavana (2026-12-20).

Soittimen tultua leikkauslista jäi näkyviin vain otsikkonsa verran, eikä
sitä käyttäjän mukaan yleensä tarvita. Nyt se on suljettu ``<details>``,
jonka tila muistetaan, ja suljettuna kuva saa tilan.
"""

from __future__ import annotations

from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "src" / "autoraffkat" / "server" / "static"


def _cuts_html() -> str:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    start = html.index('class="panel cuts"')
    return html[html.rindex("<", 0, start):html.index("</details>", start)]


def test_the_cut_list_is_a_closed_details_with_the_summary_in_its_head():
    cuts = _cuts_html()
    assert cuts.startswith("<details id=\"cuts\"")
    assert " open" not in cuts[:cuts.index(">")]
    summary = cuts[cuts.index("<summary"):cuts.index("</summary>")]
    assert 'data-t="app.cuts"' in summary and 'id="cut-summary"' in summary
    assert 'id="cut-table"' in cuts


def test_the_open_state_is_remembered():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "localStorage.getItem('autoraffkat.cuts.open')" in js
    assert "localStorage.setItem('autoraffkat.cuts.open'" in js


def test_closed_the_list_gives_its_room_to_the_picture():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    # Suljettuna lista on otsikkorivinsä kokoinen, ja vain esikatselu kasvaa.
    assert ".stage > .panel { flex: none; }" in css
    assert ".stage > .preview { flex: 1 0 auto;" in css
