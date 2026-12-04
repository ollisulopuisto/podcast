"""Käyttöliittymän savutesti.

`node --check` tarkistaa vain syntaksin. Viittaus kenttään jota ei ole
keskeyttää piirron hiljaa, ja ruudulle jää tyhjä paneeli — ei virhettä, ei
mitään. Tämä ajaa kuoren ja molemmat moduulit valeselaimessa oikealla
palvelimen tuottamalla tilalla, joten sellainen kaatuu tänne.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from podcastmagic.paths import get_resource_path
from podcastmagic.server.app import create_app

STATIC = get_resource_path("server/static")
SMOKE = Path(__file__).parent / "ui_smoke.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node puuttuu")


@needs_node
def test_interface_runs_without_errors(tmp_path, session_file):
    """Vastaukset tulevat oikealta palvelimelta, eivät käsin kirjoitettuina.

    Käsin kirjoitettu tila menee vanhaksi hiljaa: kenttä nimetään uudelleen
    palvelimella, testi jatkaa vanhalla nimellä ja käyttöliittymä on rikki
    testin ollessa vihreä.
    """
    client = TestClient(create_app(start_dir=str(session_file.parent)))
    # Siirron ennakko tarvitsee lähteen, jolla on litterointi. Kopio kelpaa:
    # saman nauhoitteen kesto on sama, joten raportti on aidosti kopioiva.
    source_file = session_file.parent / "lahde.nhsx"
    source_file.write_text(session_file.read_text(encoding="utf-8"), encoding="utf-8")
    answers = {
        "/api/state": client.get("/api/state").json(),
        "/api/job": {"running": False, "id": 0},
        "/api/job/cancel": {"cancelled": False},
        "/api/browse": client.get("/api/browse",
                                  params={"dir": str(session_file.parent)}).json(),
        "/api/exists": {"path": str(session_file), "file": True, "dir": False},
        "/api/reveal": {"ok": True},
        "/api/chain/info": client.get("/api/chain/info").json(),
        "/api/chain/run": {"id": 9, "module": "chain", "running": True,
                           "log": [], "result": {}, "elapsed": 0},
        "/api/transcribe/info": client.get("/api/transcribe/info").json(),
        "/api/transcribe/plan": client.post(
            "/api/transcribe/plan", json={"session": str(session_file)}
        ).json(),
        "/api/transcribe/verify": client.post(
            "/api/transcribe/verify", json={"session": str(session_file)}
        ).json(),
        "/api/transcribe/run": {"id": 9, "module": "transcribe", "running": True,
                                "log": [], "result": {}, "elapsed": 0},
        "/api/silence/info": client.get("/api/silence/info").json(),
        "/api/silence/preview": client.post(
            "/api/silence/preview", json={"session": str(session_file)}
        ).json(),
        "/api/silence/run": {"id": 9, "module": "silence", "running": True,
                             "log": [], "result": {}, "elapsed": 0},
        "/api/script/preview": client.post(
            "/api/script/preview", json={"session": str(session_file)}
        ).json(),
        "/api/script/run": {"id": 9, "module": "script", "running": True,
                            "log": [], "result": {}, "elapsed": 0},
        "/api/merge/info": client.get("/api/merge/info").json(),
        "/api/merge/preview": client.post(
            "/api/merge/preview",
            json={"session": str(session_file), "source": str(source_file)},
        ).json(),
        "/api/merge/run": {"id": 9, "module": "merge", "running": True,
                           "log": [], "result": {}, "elapsed": 0},
    }
    answers_file = tmp_path / "answers.json"
    answers_file.write_text(json.dumps(answers), encoding="utf-8")

    done = subprocess.run(
        ["node", str(SMOKE), str(STATIC), str(answers_file)],
        capture_output=True, text=True, timeout=60,
    )
    assert done.returncode == 0, done.stderr or done.stdout
    assert "OK" in done.stdout


def test_every_translation_key_exists_in_both_languages():
    """Puuttuva käännös näkyy avaimena ruudulla, ei virheenä."""
    text = (STATIC / "i18n.js").read_text(encoding="utf-8")
    import re

    blocks = re.findall(r"\n  (fi|en): \{(.*?)\n  \},", text, re.S)
    keys = {name: set(re.findall(r"'([\w.]+)':", body)) for name, body in blocks}
    assert keys["fi"] == keys["en"], keys["fi"] ^ keys["en"]


def test_every_data_t_key_is_translated():
    """index.html:n `data-t` ilman käännöstä jättää ruudulle avaimen."""
    import re

    html = (STATIC / "index.html").read_text(encoding="utf-8")
    strings = (STATIC / "i18n.js").read_text(encoding="utf-8")
    used = set(re.findall(r'data-t="([\w.]+)"', html))
    known = set(re.findall(r"'([\w.]+)':", strings))
    assert used <= known, used - known


def test_index_loads_every_registered_module_script():
    """Rekisterin skripti, jota index.html ei lataa, on tyhjä välilehti.

    Savutesti lataa skriptit omasta listastaan, joten se ei huomaa puutetta:
    `mod_script.js` ja `mod_merge.js` olivat rekisterissä ja tiedostoina,
    mutta eivät sivulla, ja niiden välilehdet jäivät tyhjiksi.
    """
    from podcastmagic.modules import MODULES

    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for module in MODULES:
        assert f'src="/static/{module.script}"' in html, module.script


def test_the_transcribe_panel_offers_alignment_and_disables_it_when_it_is_missing():
    """Kenttä on olemassa, ja puuttuva kohdistin näkyy kentässä eikä vasta ajon virheenä."""
    script = (STATIC / "mod_transcribe.js").read_text(encoding="utf-8")
    assert "'tr-align'" in script and "align: root.querySelector('#tr-align').checked" in script
    assert "state.info.aligner" in script and "tr.alignMissing" in script


def test_button_focus_visible_styles_defined():
    """Painikkeilla on oltava näppäimistökohdistuksen ilmaisin (:focus-visible).

    Näppäimistöllä selattaessa painikkeiden kohdistuksen on erotuttava selvästi
    ilman että hiirellä klikkaaminen jättää häiritsevää kehystä.
    """
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert "button:focus-visible" in css
    assert "var(--accent)" in css


@needs_node
def test_keyboard_shortcuts_preserve_native_text_and_do_not_run_jobs():
    """Ohje ja välilehdet eivät saa käynnistää raskasta ajoa vahingossa."""
    done = subprocess.run(
        ["node", str(Path(__file__).with_name("keyboard_shortcuts.js")), str(STATIC / "app.js")],
        capture_output=True, text=True, timeout=30,
    )
    assert done.returncode == 0, done.stderr or done.stdout
    assert "OK keyboard" in done.stdout


@needs_node
def test_tab_keyboard_behavior_moves_focus_and_preserves_browser_shortcuts():
    """Välilehtinäppäinten käyttäytyminen: valinta, tabindex, paneeli ja kohdistus yhdessä.

    Pikanäppäin siirtää kohdistuksen vain radan sisältä, ja Alt/Ctrl/Meta/
    Shift+nuolet jäävät selaimen historialle ja omille komennoille.
    """
    done = subprocess.run(
        ["node", str(Path(__file__).with_name("tab_keyboard.js")), str(STATIC / "app.js")],
        capture_output=True, text=True, timeout=30,
    )
    assert done.returncode == 0, done.stderr or done.stdout
    assert "OK tab keyboard" in done.stdout


def test_tab_navigation_and_session_have_aria_semantics():
    """Välilehdillä on roolit, kiertävä sarkainjärjestys, paneelikytkentä ja nuolinavigointi."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'role="tablist"' in html
    assert 'aria-labelledby="session-title"' in html
    assert "role: 'tab'" in app
    assert "'aria-controls': 'panels'" in app
    assert "tabindex: spec.key === this.active ? '0' : '-1'" in app
    assert "button.setAttribute('tabindex', isOn ? '0' : '-1');" in app
    assert "'aria-selected': spec.key === this.active ? 'true' : 'false'" in app
    assert "button.setAttribute('aria-selected', isOn ? 'true' : 'false');" in app
    assert "tabs.addEventListener('keydown'" in app
    assert "ArrowDown" in app and "ArrowUp" in app


def test_shortcut_controls_have_aria_keyshortcuts_and_dialog_handling():
    """Näppäinoikoteiden painikkeilla on aria-keyshortcuts ja ohjeikkunalla palautus ja sulku."""
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    # Näppäimet lukitaan rekisterissä; painikkeiden kytkennän tarkistaa
    # keyboard_shortcuts.js käyttäytymisenä.
    assert "id: 'pick', key: '⌘ / Ctrl + O', aria: 'Meta+O Control+O'" in app
    assert "id: 'help', key: '? / F1', aria: '? F1'" in app
    assert "dialog.addEventListener('click', (e) => {" in app
    assert "e.target === dialog" in app
    assert "this.shortcutReturn" in app
    assert "kbd {" in css


def test_job_progress_and_log_toggle_have_accessibility_semantics():
    """Työpalkin edistymisellä on progressbar-semantiikka ja lokinapilla aria-expanded."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'id="job-fill"' in html
    assert 'role="progressbar"' in html
    assert 'aria-valuemin="0"' in html
    assert 'aria-valuemax="100"' in html
    assert 'aria-controls="job-log"' in html
    assert 'aria-expanded="false"' in html
    assert "fill.setAttribute('aria-valuenow'" in app
    assert "jobLogToggle.setAttribute('aria-expanded'" in app


def test_language_controls_have_group_and_pressed_accessibility_semantics():
    """Kielivalitsimella on role="group", nimilappu ja valintatila ruudunlukijalle."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    i18n = (STATIC / "i18n.js").read_text(encoding="utf-8")
    assert '<span id="language" class="langs" role="group" data-t-aria-label="app.languages"></span>' in html
    assert "'app.languages': 'Kieli'" in i18n
    assert "'app.languages': 'Language'" in i18n
    assert "'lang.fi': 'Suomi'" in i18n
    assert "'lang.en': 'English'" in i18n
    assert "aria-label" in app and "aria-pressed" in app


def test_file_browser_has_dialog_semantics_and_dismiss_controls():
    """Tiedostoselaimella on dialogirooli, aria-expanded ja sulkemismahdollisuudet."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    i18n = (STATIC / "i18n.js").read_text(encoding="utf-8")
    assert 'aria-haspopup="dialog"' in html
    assert 'aria-controls="browser"' in html
    assert 'role="dialog"' in html
    assert 'data-t-aria-label="app.browser"' in html
    assert "'app.browser': 'Tiedostoselain'" in i18n
    assert "'app.browser': 'File browser'" in i18n
    assert "closeBrowser" in app
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert ".browser li button:focus-visible" in css
    assert ".browser .here button:focus-visible" in css


def test_job_result_has_status_live_region_accessible_label_and_copy_button():
    """Valmiin tuloksen laatikolla on tilatiedote ruudunlukijalle, nimilappu ja kopiointinappi."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    i18n = (STATIC / "i18n.js").read_text(encoding="utf-8")

    assert 'id="job-result" class="exported hidden" role="status" aria-live="polite"' in html
    assert "'app.copy': 'Kopioi polku'" in i18n
    assert "'app.copy': 'Copy path'" in i18n
    assert "'app.copied': 'Kopioitu!'" in i18n
    assert "'app.copied': 'Copied!'" in i18n
    assert "'app.copyFailed': 'Kopiointi epäonnistui'" in i18n
    assert "'app.copyFailed': 'Copy failed'" in i18n
    assert "'aria-label': this.t('app.done')" in app
    assert "onfocus: (event) => event.target.select()" in app
    assert "navigator.clipboard?.writeText" in app
    assert "app.copyFailed" in app
