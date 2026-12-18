"""Aloitusnäkymä: pudotusalue, kun projektia ei ole auki."""

from pathlib import Path

STATIC = Path(__file__).parent.parent / "src/autoraffkat/server/static"


def test_start_view_follows_the_import_sheet():
    # CSS piilottaa aloituksen sisarvalitsimella, joten järjestys merkitsee.
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="start-import"' in html and 'id="start-open"' in html
    assert html.index('id="media-sync"') < html.index('id="start"')


def test_empty_state_hides_the_workspace_and_keeps_the_actions_visible():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert "body.empty main.workspace" in css
    assert "#media-sync:not(.hidden) ~ #start" in css
    actions = css.split(".sync-actions {")[-1].split("}")[0]
    assert "sticky" in actions


def test_the_start_view_leads_to_the_trailer_page_too():
    # Aloitusnäkymä piilottaa otsakkeen ja sen Trailer-linkin: ilman tätä
    # 9:16-trailerin teko näytti vaativan median synkkauksen ensin.
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    start = html[html.index('id="start"'):html.index("</section>", html.index('id="start"'))]
    assert 'id="start-trailer"' in start and 'data-t="start.trailer"' in start
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "$('start-trailer').addEventListener('click', () => nativeRun('trailer'));" in js
    i18n = (STATIC / "i18n.js").read_text(encoding="utf-8")
    assert i18n.count("'start.trailer':") == 2


def test_sync_row_checkboxes_keep_their_own_size():
    """Käyttäjän kolmen puhujan tuonti (2026-12-18): ``.sync-source input``
    venytti myös kameran puhujavalinnat koko levyisiksi, jolloin ruudut ja
    nimet menivät päällekkäin ja viimeinen nimi jäi siirtopalkin alle."""
    import re

    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert not re.search(r"^\.sync-source input\s*\{", css, re.M)
    assert ".sync-speaker { width: 100%; }" in css  # nimikenttä venyy yhä
    covers = css.split(".sync-covers {")[1].split("}")[0]
    assert "min-width: 0" in covers
