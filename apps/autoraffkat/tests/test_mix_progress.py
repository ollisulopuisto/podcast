"""Äänen käsittelyn edistyminen otsikkorivillä.

pp 61 (2026-12-18): käsittely valmistui, mutta otsikko näytti «Processing…
2 %» ja Stop-nappia. Kyselyn piirto ohitti koko äänipaneelin, kun kohdistus
oli paneelissa (Sound-välilehden säädin), ja ohitus vei mukanaan myös
otsikkorivin napin, joka ei ole paneelissa. Kysely loppui ajon valmistuttua,
joten nappi jäi ensimmäiseen piirrettyyn lukemaan.
"""

from pathlib import Path

APP = (Path(__file__).resolve().parents[1] / "src" / "autoraffkat" / "server" / "static"
       / "app.js").read_text(encoding="utf-8")


def _body(name: str) -> str:
    start = APP.index(f"function {name}(")
    return APP[start:APP.index("\n}\n", start)]


def test_the_header_button_is_redrawn_even_when_the_panel_keeps_its_focus():
    body = _body("renderAudio")
    guard = body.index("host.contains(document.activeElement)) return")
    assert body.index("renderMixButton()") < guard


def test_the_poll_draws_the_final_state_before_it_stops():
    body = _body("watchMix")
    assert body.index("renderMixButton()") < body.index("clearInterval(mixTimer);\n", body.index("setInterval"))
