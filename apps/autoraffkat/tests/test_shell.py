"""Käyttöliittymän kehys: esikatselu vasemmalla, välilehdellinen tarkastin oikealla."""

import os
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "src" / "autoraffkat" / "server" / "static"
VOID = {"input", "meta", "link", "br", "img"}


class Ancestors(HTMLParser):
    """Jokaisen ``id``llisen elementin esivanhemmat: (tagi, attribuutit)."""

    def __init__(self):
        super().__init__()
        self.stack, self.found = [], {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.found[attrs["id"]] = [*self.stack, (tag, attrs)]
        if tag not in VOID:
            self.stack.append((tag, attrs))

    def handle_endtag(self, tag):
        while self.stack and self.stack.pop()[0] != tag:
            pass


def page():
    parser = Ancestors()
    parser.feed((STATIC / "index.html").read_text(encoding="utf-8"))
    return parser.found


def tab_of(chain):
    return next((a["data-tab"] for _, a in chain if "data-tab" in a), None)


def classes(chain):
    return {c for _, a in chain for c in (a.get("class") or "").split()}


def test_every_setting_panel_sits_in_its_inspector_tab():
    found = page()
    wanted = {
        "patch": "people", "rhythm-rules": "cut", "cut-rows": "cut",
        "audio-panel": "sound", "package-panel": "package",
        "inserts-panel": "inserts", "project-title": "project", "paths": "project",
    }
    for element, tab in wanted.items():
        assert tab_of(found[element]) == tab, element
        assert "inspector" in classes(found[element]), element


def test_preview_and_cut_list_share_the_stage():
    found = page()
    for element in ("bar", "cut-table"):
        assert "stage" in classes(found[element]), element
        assert "workspace" in classes(found[element]), element


def test_the_tabs_are_one_choice_among_native_radios():
    text = (STATIC / "index.html").read_text(encoding="utf-8")
    for tab in ("people", "cut", "sound", "package", "inserts", "project"):
        assert f'type="radio" name="inspector-tab" value="{tab}"' in text
    assert 'src="/static/shell.js"' in text


def test_the_page_script_tells_the_shell_which_project_is_open():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "Shell.page.project(state)" in app


def test_tabs_open_where_the_work_is():
    if shutil.which("node") is None:
        # CI:ssä puuttuva node on virhe: ohitettu testi näyttää vihreältä.
        assert not os.environ.get("CI"), "node puuttuu CI-ajurilta"
        pytest.skip("node puuttuu")
    done = subprocess.run(
        ["node", str(Path(__file__).with_name("shell_smoke.js")), str(STATIC)],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert done.returncode == 0, done.stderr or done.stdout
    assert "OK shell" in done.stdout


def ids_above(chain):
    return {a.get("id") for _, a in chain}


def test_file_actions_sit_in_one_menu_so_the_toolbar_fits_one_row():
    found = page()
    for button in ("open-media", "open", "reload", "relink"):
        assert "file-menu" in ids_above(found[button]), button
        assert "document-controls" in ids_above(found[button]), button
    text = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "header-top" not in text
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert "header { flex-wrap: nowrap" in css


def test_language_and_shortcuts_moved_to_the_project_tab():
    found = page()
    for element in ("language", "shortcuts"):
        assert tab_of(found[element]) == "project", element


def test_the_speakers_are_named_before_anything_asks_who_is_visible():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    body = app[app.index("function renderTracks()"):app.index("function renderGlobals()")]
    assert body.index("T('coverage.audio')") < body.index("T('coverage.title')")


def test_people_tab_has_no_redundant_heading_or_help():
    static = Path(__file__).parent.parent / "src/autoraffkat/server/static"
    assert 'data-t="app.tracks"' not in (static / "index.html").read_text(encoding="utf-8")
    assert "coverage.hint" not in (static / "app.js").read_text(encoding="utf-8")


def test_cut_is_the_first_tab():
    html = (Path(__file__).parent.parent
            / "src/autoraffkat/server/static/index.html").read_text(encoding="utf-8")
    assert html.index('value="cut"') < html.index('value="people"')
