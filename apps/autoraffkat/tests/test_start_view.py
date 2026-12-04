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
