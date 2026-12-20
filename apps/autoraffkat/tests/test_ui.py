"""Käyttöliittymän savutesti.

`node --check` tarkistaa vain syntaksin. Määrittelemätön muuttuja pääsi kerran
läpi: `renderAudio` viittasi poistettuun `busy`-muuttujaan, jolloin koko piirto
keskeytyi ja «Lue uudestaan» jäi ikuisesti kehräämään. Tämä ajaa
piirtofunktiot valeselaimessa oikealla palvelimen tuottamalla tilalla, joten
ajonaikainen virhe kaatuu tänne eikä käyttäjän ruudulle.
"""

import json
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from autoraffkat.model import (
    ROLE_CLOSE,
    ROLE_GROUP,
    ROLE_MIC,
    ROLE_WIDE,
    Globals,
    TrackConfig,
)
from autoraffkat.server.app import AppState, _state_json, create_app

STATIC = (
    Path(__file__).resolve().parents[1] / "src" / "autoraffkat" / "server" / "static"
)
SMOKE = Path(__file__).parent / "ui_smoke.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node puuttuu")


def _roles():
    return {
        "WIDE": TrackConfig(role=ROLE_WIDE),
        "CLOSE_A": TrackConfig(role=ROLE_CLOSE, speaker="Host"),
        # Ryhmäkuva mukaan, jotta sen kortti, palkin väri ja leikkauslistan
        # nimi piirtyvät oikealla palvelimen tilalla.
        "CLOSE_B": TrackConfig(role=ROLE_GROUP, covers=["Host", "Guest"]),
        "host Track1": TrackConfig(role=ROLE_MIC, speaker="Host"),
        "guest Track2": TrackConfig(role=ROLE_MIC, speaker="Guest"),
    }


@needs_node
def test_interface_renders_without_errors(scratch_xml, tmp_path):
    """Jokainen piirtofunktio ajetaan molemmilla kielillä.

    Tila tulee palvelimelta oikeasti eikä käsin kirjoitettuna, joten testi
    huomaa myös sen jos kenttä nimetään uudelleen vain toisessa päässä.
    """
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    for _ in range(200):
        if state.progress.get("ready"):
            break
        time.sleep(0.05)

    from fastapi.testclient import TestClient

    client = TestClient(create_app(state))
    payload = {
        "tracks": {k: v.to_json() for k, v in _roles().items()},
        "globals": Globals().to_json(),
    }
    latest = client.post("/api/settings", json=payload).json()
    assert latest.get("ok"), latest.get("problems")
    # Istujat tulevat vain mitatusta joukkotaulukosta, jota fixturessa ei
    # ole; ilman tätä kortin istujarivi jäisi piirtämättä ja testaamatta.
    latest["seats"] = {"WIDE": [
        {"part": "WIDE 01.mp4", "media": "WIDE 01.mp4", "at": 4.0,
         "order": ["Host", "Guest"], "margin": 0.1, "manual": False,
         "faces": [{"x": 0.1, "y": 0.2, "w": 0.1, "h": 0.2, "name": "Host"},
                   {"x": 0.4, "y": 0.2, "w": 0.1, "h": 0.2, "name": ""},
                   {"x": 0.7, "y": 0.2, "w": 0.1, "h": 0.2, "name": "Guest"}]},
        {"part": "WIDE 02.mp4", "media": "WIDE 02.mp4", "at": 0.0, "order": ["Host"],
         "margin": 0.0, "manual": False,
         "faces": [{"x": 0.3, "y": 0.2, "w": 0.1, "h": 0.2, "name": "Host"}]},
    ]}

    state_file = tmp_path / "state.json"
    latest_file = tmp_path / "latest.json"
    state_file.write_text(json.dumps(_state_json(state)), encoding="utf-8")
    latest_file.write_text(json.dumps(latest), encoding="utf-8")

    done = subprocess.run(
        ["node", str(SMOKE), str(STATIC), str(state_file), str(latest_file)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr or done.stdout


@needs_node
def test_smoke_catches_an_undefined_variable(tmp_path):
    """Vartio itse vartijalle.

    Jos savutesti ei huomaa määrittelemätöntä muuttujaa, se ei suojaa
    miltään — ja juuri sen se jätti huomaamatta viimeksi.
    """
    broken = tmp_path / "static"
    shutil.copytree(STATIC, broken)
    app = broken / "app.js"
    text = app.read_text(encoding="utf-8")
    marker = "function renderLegend() {"
    assert marker in text
    app.write_text(
        text.replace(marker, marker + "\n  puuttuvaMuuttuja.x;", 1), encoding="utf-8"
    )

    empty = tmp_path / "empty.json"
    empty.write_text(
        json.dumps(
            {
                "tracks": [],
                "globals": Globals().to_json(),
                "audio": {},
                "mix": {"progress": {}},
                "languages": ["fi", "en"],
                "language": "fi",
                "kind": "multicam",
                "fps": 25,
                "parts": 2,
                "output_path": "/x",
                "settings_path": "/y",
                "name": "t",
            }
        ),
        encoding="utf-8",
    )

    done = subprocess.run(
        ["node", str(SMOKE), str(broken), str(empty), str(empty)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode != 0
    assert "puuttuvaMuuttuja" in (done.stderr + done.stdout)


def _strings():
    """`i18n.js`:n avaimet kielittäin. Luetaan tekstinä, jotta tämä toimii
    ilman nodea: kääntämättömän merkkijonon huomaaminen ei saa olla kiinni
    siitä onko koneella JavaScript-ajoympäristö."""
    text = (STATIC / "i18n.js").read_text(encoding="utf-8")
    out = {}
    for lang in ("fi", "en"):
        start = text.index(f"\n  {lang}: {{") + len(f"\n  {lang}: {{")
        depth, end = 1, start
        while depth:
            if text[end] == "{":
                depth += 1
            elif text[end] == "}":
                depth -= 1
            end += 1
        out[lang] = set(re.findall(r"^\s*'([^']+)':", text[start:end], re.M))
    return out


def test_every_visible_string_is_translated_in_both_languages():
    """Kovakoodattu merkkijono näkyy väärällä kielellä eikä kukaan huomaa.

    Leikkauslistassa luki «Laaja» englanninkielisessä käyttöliittymässä, ja
    kuvien määrä oli suoraan koodissa suomeksi. Tämä ei löydä kovakoodattua
    tekstiä, mutta löytää sen mitä se voi: avaimen joka on vain toisessa
    kielessä, ja avaimen jota koodi kysyy muttei ole olemassa.
    """
    strings = _strings()
    assert strings["fi"], "i18n.js:n avaimia ei löytynyt"
    assert strings["fi"] == strings["en"], (
        f"vain fi: {sorted(strings['fi'] - strings['en'])}, "
        f"vain en: {sorted(strings['en'] - strings['fi'])}"
    )

    app = (STATIC / "app.js").read_text(encoding="utf-8")
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    used = set(re.findall(r"T\(\s*'([^']+)'", app))
    used |= set(re.findall(r'data-t="([^"]+)"', html))
    # Kootut avaimet (`kind.${...}`) eivät näy suoraan, joten ne tarkistetaan
    # etuliitteen kautta.
    for prefix in re.findall(r"T\(`([a-z]+)\.\$\{", app):
        assert any(k.startswith(prefix + ".") for k in strings["fi"]), prefix
    missing = sorted(used - strings["fi"])
    assert not missing, f"i18n.js:stä puuttuu: {missing}"


def test_button_focus_visible_styles_defined():
    """Painikkeilla on oltava näppäimistökohdistuksen ilmaisin (:focus-visible).

    Näppäimistöllä selattaessa painikkeiden kohdistuksen on erotuttava selvästi
    ilman että hiirellä klikkaaminen jättää häiritsevää kehystä.
    """
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert "button:focus-visible" in css
    assert "var(--accent)" in css


def test_banner_and_progressbar_accessibility_semantics():
    """Ilmoituspalkilla on role="alert" ja edistymispalkilla progressbar-semantiikka."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert '<div id="banner" class="banner hidden" role="alert"></div>' in html
    assert "fill.setAttribute('role', 'progressbar');" in app
    assert "fill.setAttribute('aria-label', T('app.progress'));" in app
    assert "fill.setAttribute('aria-valuemin', '0');" in app
    assert "fill.setAttribute('aria-valuemax', '100');" in app
    assert "fill.setAttribute('aria-valuenow', String(percent));" in app


def test_static_icon_files_exist():
    """Varmistaa että käyttöliittymän tarvitsemat kuvakkeet ovat olemassa."""
    for name in (
        "favicon.ico",
        "favicon.png",
        "favicon.svg",
        "apple-touch-icon.png",
        "icon.png",
    ):
        icon_file = STATIC / name
        assert icon_file.is_file(), f"{name} puuttuu staattisista tiedostoista"
        assert icon_file.stat().st_size > 0, f"{name} on tyhjä tiedosto"


def test_root_icon_endpoints_return_ok(scratch_xml):
    """Selainten suoraan kyselemät juuripolut /favicon.ico ja /apple-touch-icon.png toimivat."""
    from fastapi.testclient import TestClient

    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    client = TestClient(create_app(state))

    res_ico = client.get("/favicon.ico")
    assert res_ico.status_code == 200
    assert len(res_ico.content) > 0

    res_apple = client.get("/apple-touch-icon.png")
    assert res_apple.status_code == 200
    assert len(res_apple.content) > 0


def test_exported_result_has_status_live_region_accessible_label_and_copy_button():
    """Valmiin XML-viennin laatikolla on tilatiedote ruudunlukijalle, nimilappu ja kopiointinappi."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    i18n = (STATIC / "i18n.js").read_text(encoding="utf-8")

    assert 'id="exported" class="exported hidden" role="status" aria-live="polite"' in html
    assert "'app.copy': 'Kopioi polku'" in i18n
    assert "'app.copy': 'Copy path'" in i18n
    assert "'app.copied': 'Kopioitu'" in i18n
    assert "'app.copied': 'Copied'" in i18n
    assert "'app.copyFailed': 'Kopiointi epäonnistui'" in i18n
    assert "'app.copyFailed': 'Copy failed'" in i18n
    assert "field.setAttribute('aria-label', T('path.export'));" in app
    assert "field.addEventListener('focus', () => field.select());" in app
    assert "navigator.clipboard?.writeText" in app
    assert "app.copyFailed" in app
    # Hylätyn writeText-kutsun jälkeen yritetään vanhaa kopiointikomentoa
    # sen sijaan, että ilmoitettaisiin heti epäonnistumisesta.
    assert "if (!ok && document.execCommand)" in app


TRAILER_SMOKE = Path(__file__).parent / "trailer_smoke.js"


def _trailer_smoke(static, lang):
    return subprocess.run(
        ["node", str(TRAILER_SMOKE), str(static), lang],
        capture_output=True, text=True, timeout=60)


@needs_node
@pytest.mark.parametrize("lang", ["fi", "en"])
def test_trailer_page_runs_every_handler_without_errors(lang):
    done = _trailer_smoke(STATIC, lang)
    assert done.returncode == 0, done.stderr or done.stdout


@needs_node
def test_trailer_smoke_catches_a_stale_preview_and_an_undefined_variable(tmp_path):
    """Vartio itse vartijalle: sama vika jonka Devin löysi, ja sekin jota ``node --check`` ei näe."""
    stale = tmp_path / "stale"
    shutil.copytree(STATIC, stale)
    js = stale / "trailer.js"
    text = js.read_text(encoding="utf-8")
    marker = "  if (sel > i) sel += 1;\n  renderList();\n  showFrame();"
    assert marker in text
    js.write_text(text.replace(marker, "  if (sel > i) sel += 1;\n  renderList();", 1),
                  encoding="utf-8")
    assert _trailer_smoke(stale, "fi").returncode != 0

    broken = tmp_path / "broken"
    shutil.copytree(STATIC, broken)
    js = broken / "trailer.js"
    text = js.read_text(encoding="utf-8")
    marker = "function drawComposite() {"
    js.write_text(text.replace(marker, marker + "\n  puuttuvaMuuttuja.x;", 1),
                  encoding="utf-8")
    assert _trailer_smoke(broken, "fi").returncode != 0
