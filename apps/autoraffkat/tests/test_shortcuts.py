"""Pikanäppäimet löytyvät käyttöliittymästä, eivät vain koodista.

Näppäimiä oli kaksi, ⌘E ja ⌘O, ja ne näkyivät vain painikkeiden kyljessä
kovakoodattuna «⌘»-merkkinä — myös Windowsissa, jossa näppäin on Ctrl.
Kolmas, raitakortin nosto Enterillä tai välilyönnillä, ei näkynyt missään.
Nyt jokainen näppäin on yhdessä luettelossa (`SHORTCUTS` app.js:ssä), ja
siitä syntyvät näppäinkäsittelijä, painikkeiden vihjeet ja ohjeikkuna.

Mittaus tehdään valeselaimessa (`ui_shortcuts.js`), joka painaa näppäimiä ja
kertoo mitä tapahtui; väitteet ovat tässä, jotta jokainen lupaus on oma
testinsä.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = (
    Path(__file__).resolve().parents[1] / "src" / "autoraffkat" / "server" / "static"
)
HARNESS = Path(__file__).parent / "ui_shortcuts.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node puuttuu")


def _measure(platform):
    done = subprocess.run(
        ["node", str(HARNESS), str(STATIC), platform],
        capture_output=True,
        text=True,
        # Node writes UTF-8; Windows' default locale may decode ⌘ incorrectly.
        encoding="utf-8",
        timeout=120,
    )
    assert done.returncode == 0, done.stderr or done.stdout
    return json.loads(done.stdout)


@pytest.fixture(scope="module")
def mac():
    return _measure("mac")


@pytest.fixture(scope="module")
def other():
    return _measure("other")


@pytest.fixture(scope="module", params=["mac", "other"])
def run(request, mac, other):
    return {"mac": mac, "other": other}[request.param]


@needs_node
def test_the_harness_ran_without_errors(run):
    """Mittari itse ei saa kaatua kesken: puuttuva tulos näyttäisi vihreältä."""
    assert not run["errors"], run["errors"]


@needs_node
def test_the_registry_holds_every_shortcut_that_exists(run):
    """Luettelo on olemassa ja siinä on ainakin ne näppäimet jotka olivat jo.

    ⌘E vie, ⌘O avaa, ? avaa ohjeen ja Esc sulkee sen. Esikatselun rulla,
    veto ja tuplaklikkaus ovat hiiren
    eleitä, mutta yhtä piilossa, joten ne ovat samassa luettelossa.
    """
    ids = {s["id"] for s in run["registry"]}
    assert {"open", "export", "help", "close"} <= ids, ids
    combos = {s["id"]: s["combos"] for s in run["registry"]}
    assert {"key": "e", "mod": True} in combos["export"]
    assert {"key": "o", "mod": True} in combos["open"]
    assert {"key": "?", "mod": False} in combos["help"]
    assert {"key": "Escape", "mod": False} in combos["close"]


@needs_node
def test_every_shortcut_appears_in_the_sheet_in_both_languages(run):
    """(i) Ohjeikkuna syntyy luettelosta, joten jokainen rivi on siinä.

    Rivillä on käännetty selitys ja näppäin, ja kumpikin kieli piirtää
    saman joukon.
    """
    ids = [s["id"] for s in run["registry"]]
    assert ids
    for lang in ("fi", "en"):
        sheet = run["sheet"][lang]
        assert sorted(sheet["ids"]) == sorted(ids), lang
        labels = run["hints"][lang]["labels"]
        for sid in ids:
            assert labels[sid] in sheet["rows"][sid], (lang, sid)
        for group, title in run["hints"][lang]["groups"].items():
            assert title in sheet["text"], (lang, group)
        assert sheet["labelledby"], "ikkunalla ei ole otsikkoa ruudunlukijalle"
    assert run["sheet"]["fi"]["text"] != run["sheet"]["en"]["text"]


@needs_node
def test_window_shortcuts_are_documented_but_never_dispatched(run):
    """⌘M pienentää ja ⌘W sulkee ikkunan — AppKit hoitaa, sivu ei.

    Ikkunavalikon kiihdytysnäppäimet ovat natiivin valikon, joten sivun
    näppäinkäsittelijä ei saa syödä niitä: scope jää tyhjäksi. Ne ovat
    rekisterissä vain, jotta ohjeikkuna voi kertoa niistä.
    """
    rows = {s["id"]: s for s in run["registry"]}
    assert {"windowMinimize", "windowClose"} <= set(rows), list(rows)
    assert rows["windowMinimize"]["combos"] == [{"key": "m", "mod": True}]
    assert rows["windowClose"]["combos"] == [{"key": "w", "mod": True}]
    assert rows["windowMinimize"]["scope"] == []
    assert rows["windowClose"]["scope"] == []


@needs_node
def test_window_shortcuts_match_the_appkit_bindings(run):
    """Rekisterin rivit vastaavat OS_WINDOW_ACTIONS -sidoksia.

    Muuten ohje kertoo näppäimestä joka ei tee mitään, tai AppKit
    kaappaa näppäimen jota ohje ei tunne.
    """
    from autoraffkat.native_menu import OS_WINDOW_ACTIONS

    rows = {s["id"]: s for s in run["registry"]}
    native = {key for _, key in OS_WINDOW_ACTIONS.values()}
    assert rows["windowMinimize"]["combos"][0]["key"] in native
    assert rows["windowClose"]["combos"][0]["key"] in native


@needs_node
def test_every_shortcut_label_has_a_translation_in_both_languages(run):
    """(i) Uusi näppäin ilman käännöstä näkyisi ruudulla avaimena."""
    fi, en = set(run["strings"]["fi"]), set(run["strings"]["en"])
    needed = set()
    for s in run["registry"]:
        needed.add(s["label"])
        if s["text"]:
            needed.add(s["text"])
        if s["pointer"]:
            needed.add(s["pointer"])
    needed |= {f"keys.group.{g}" for g in run["groups"]}
    needed |= {"keys.title", "keys.button", "keys.close.button", "keys.space", "keys.or"}
    assert needed - fi == set(), sorted(needed - fi)
    assert needed - en == set(), sorted(needed - en)
    assert {s["group"] for s in run["registry"]} <= set(run["groups"])


@needs_node
def test_the_handler_reacts_only_to_registered_keys(run):
    """(ii) Näppäinkäsittelijä ei voi kasvattaa dokumentoimatonta näppäintä.

    Mittari painaa jokaista tulostettavaa merkkiä ja nimettyä näppäintä
    kahdeksalla muuntimien yhdistelmällä — sivulla, tekstikentässä ja avoimessa
    ikkunassa — ja kirjaa jokaisen johon jokin reagoi.
    Jokaisen on löydyttävä luettelosta samassa tilassa. Ainoa poikkeus on
    Tab avoimessa ikkunassa: se on kohdistuksen loukku, ei pikanäppäin.
    """
    battery = run["battery"]
    for where in ("page", "field", "sheet"):
        rows = battery[where]
        stray = [
            r
            for r in rows
            if not r["matched"] and not (where == "sheet" and r["key"] == "Tab")
        ]
        assert not stray, (where, stray)
    keys = {(r["key"], tuple(r["mods"])) for r in battery["page"]}
    assert ("e", ("metaKey",)) in keys
    assert (("o", ("ctrlKey",)) in keys) == (run["platform"] != "mac")
    assert ("?", ()) in keys and ("?", ("shiftKey",)) in keys


@needs_node
def test_every_keydown_listener_goes_through_the_registry():
    """Sivun pikanäppäimet käyttävät yhteistä rekisterikäsittelijää.

    Henkilön lisäyskentän Enter on paikallinen lomaketoiminto, ei pikanäppäin.
    """
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "window.addEventListener('keydown', (e) => onShortcutKey(e));" in app
    assert "card.addEventListener('keydown'" not in app
    assert "if (event.key === 'Enter') add();" in app
    # Myös trailer-sivun näppäimet menevät jaetun rekisterin kautta.
    trailer = (STATIC / "trailer.js").read_text(encoding="utf-8")
    assert "shortcutKeyIn(TRAILER_SHORTCUTS" in trailer


def test_the_shared_shortcut_machinery_loads_before_both_pages_and_is_versioned():
    """shortcuts.js ennen app.js:ää ja trailer.js:ää, ja muokkausaikaversiona."""
    index = (STATIC / "index.html").read_text(encoding="utf-8")
    assert index.index("/static/shortcuts.js") < index.index("/static/app.js")
    trailer = (STATIC / "trailer.html").read_text(encoding="utf-8")
    assert trailer.index("/static/shortcuts.js") < trailer.index("/static/trailer.js")
    server = (STATIC.parent / "app.py").read_text(encoding="utf-8")
    assert '"shortcuts.js"' in server


@needs_node
def test_a_single_key_does_nothing_while_typing(run):
    """Kirjoittaminen kenttään ei laukaise yksinäistä näppäintä.

    Kentässä reagoivat vain muuntimelliset (⌘E, ⌘O), kuten ennenkin.
    """
    for r in run["battery"]["field"]:
        assert {"metaKey", "ctrlKey"} & set(r["mods"]), r
    for name, typed in run["scenarios"]["typed"].items():
        assert not typed["opened"], name
        assert not typed["prevented"], name


@needs_node
def test_question_mark_opens_the_sheet_and_escape_closes_it(run):
    """(iii) ? avaa, kohdistus siirtyy ikkunaan, Esc sulkee ja palauttaa sen."""
    sc = run["scenarios"]
    assert sc["questionOpens"]
    assert sc["questionPrevented"]
    assert sc["focusInside"] in ("child", "sheet")
    assert sc["escapeCloses"]
    assert sc["escapePrevented"]
    assert sc["focusReturned"]
    assert sc["questionToggles"] and sc["toggleFocusReturned"]
    assert sc["checkboxOpens"], "valintaruutu ei ole kirjoituskenttä"
    assert not sc["cmdQuestionOpens"], "⌘? kuuluu selaimelle"


@needs_node
def test_focus_is_trapped_in_the_open_sheet(run):
    sc = run["scenarios"]
    assert sc["tabStaysInside"] and sc["tabPrevented"]
    assert sc["shiftTabStaysInside"]
    assert sc["escapedFocusReturns"]


@needs_node
def test_the_header_button_opens_the_sheet_and_it_can_be_closed(run):
    """Näkyvä tie ohjeeseen: painike otsikossa ja sulkupainike ikkunassa."""
    sc = run["scenarios"]
    assert sc["buttonOpens"] and sc["buttonFocusReturned"]
    assert sc["closeButton"] and sc["closeButton"]["aria"]
    assert sc["closeButtonCloses"]
    assert sc["nativeCloseReturnsFocus"], "selaimen oma Esc ohitti palautuksen"
    for lang in ("fi", "en"):
        hint = run["hints"][lang]["shortcuts"]
        assert hint["kbd"] == ["?"], hint
        assert hint["aria"] == "?"


@needs_node
def test_the_sheet_follows_the_language(run):
    """(iii) Kielen vaihto piirtää avoimen ikkunan uudelleen, auki."""
    sc = run["scenarios"]["langSwitch"]
    assert sc["fi"] != sc["en"]
    assert run["hints"]["en"]["labels"]["export"] in sc["en"]
    assert run["hints"]["fi"]["labels"]["export"] in sc["fi"]
    assert sc["stillOpen"] and sc["focusInside"]
    assert run["scenarios"]["redrawAllRendersStatic"]


@needs_node
def test_is_mac_like_reads_the_platform(mac):
    """(iv) macOS ja iPadOS ovat Mac; Windows, Linux ja tuntematon eivät."""
    assert mac["macLike"] == {
        "MacIntel": True,
        "iPad": True,
        "uaData macOS": True,
        "Win32": False,
        "Linux": False,
        "uaData Windows": False,
        "ua only Mac": True,
        "none": False,
    }


@needs_node
def test_the_modifier_is_cmd_on_a_mac_and_ctrl_elsewhere(mac, other):
    """(iv) ⌘ Macissa, Ctrl muualla — painikkeessa, vihjeessä ja ikkunassa.

    Kovakoodattu ⌘ näytti Windowsissa näppäimen jota siinä ei ole.
    """
    for lang in ("fi", "en"):
        assert mac["hints"][lang]["export"]["kbd"] == ["⌘E"]
        assert mac["hints"][lang]["open"]["kbd"] == ["⌘O"]
        assert other["hints"][lang]["export"]["kbd"] == ["Ctrl+E"]
        assert other["hints"][lang]["open"]["kbd"] == ["Ctrl+O"]
        assert "⌘E" in mac["hints"][lang]["export"]["title"]
        assert "Ctrl+E" in other["hints"][lang]["export"]["title"]
        assert "⌘E" in mac["sheet"][lang]["rows"]["export"]
        assert "Ctrl+E" in other["sheet"][lang]["rows"]["export"]
        assert "⌘" not in other["sheet"][lang]["text"]
    # Macissa ruudunlukijalle vain Command.
    assert mac["hints"]["en"]["export"]["aria"] == "Meta+E"
    assert other["hints"]["en"]["export"]["aria"] == "Meta+E Control+E"


@needs_node
def test_the_old_shortcuts_still_work(run):
    """⌘E ja Ctrl+O tekevät saman kuin ennen, myös tekstikentästä."""
    sc = run["scenarios"]
    assert sc["cmdE"] == {"exports": 1, "prevented": True}
    mac = run["platform"] == "mac"
    # Vaihdon kanssa E renderöi, joten vienti ei enää lähde siitä.
    assert sc["ctrlShiftE"] == 1
    assert sc["ctrlOFromField"] == {"opens": 0 if mac else 1, "prevented": not mac}
    assert sc["cmdEFromSheet"] == {"exports": 1, "closed": True}


@needs_node
def test_shift_tells_apart_the_command_pairs(run):
    """⌘R lataa uudestaan ja ⇧⌘R renderöi; ⌘Z kumoaa ja ⇧⌘Z tekee uudelleen."""
    pairs = run["scenarios"]["shiftPairs"]
    assert pairs["cmdR"] == ["reload"]
    assert pairs["cmdShiftR"] == ["render"]
    # ⇧⌘E kuuluu ⌘E:n (vienti) pariksi ja näkyy ensin; vanha ⇧⌘R jää toiseksi.
    assert pairs["cmdE"] == ["export"]
    assert pairs["cmdShiftE"] == ["render"]
    assert pairs["renderKeys"] == ["Meta+Shift+E", "Meta+Shift+R"]
    assert pairs["cmdZ"] == ["undo"]
    assert pairs["cmdShiftZ"] == ["redo"]


@needs_node
def test_mac_control_and_focused_text_history():
    """Macissa Control ja tekstin kumoaminen eivät aja projektikomentoja."""
    done = subprocess.run(
        ["node", str(HARNESS.with_name("ui_mac_shortcut_ownership.js"))],
        capture_output=True, text=True, encoding="utf-8", timeout=20,
    )
    assert done.returncode == 0, done.stderr or done.stdout


# ------------------------------------------------------------ komentopaletti (#281)


@needs_node
def test_the_palette_rows_and_keys_come_from_the_registry(run):
    """⌘K avaa palettin, jonka rivit ovat rekisterin rivejä luonnoksen järjestyksessä.

    Ensimmäinen rivi saa Enterin, loput Option+2…9:n; nimet ja näppäimet
    luetaan riveiltä, joten uusi toiminto tulee palettiin ilman toista luetteloa.
    """
    px = run["scenarios"]["palette"]
    assert px["opens"] and px["prevented"] and px["focusInInput"]
    assert px["rows"] == ["mix", "render", "reload", "export", "open", "openMedia",
                          "trailer", "renderStop", "undo"]
    ids = {s["id"] for s in run["registry"]}
    assert set(px["rows"]) <= ids
    alt = "⌥" if run["platform"] == "mac" else "Alt+"
    assert px["slots"] == ["Enter"] + [f"{alt}{n}" for n in range(2, 10)]
    cmd = "⌘" if run["platform"] == "mac" else "Ctrl+"
    assert px["labels"][3].startswith("Export XML") and f"{cmd}E" in px["labels"][3]
    keys = {s["id"]: s["combos"] for s in run["registry"]}
    assert keys["palette"] == [{"key": "k", "mod": True}]
    assert [c["key"] for c in keys["paletteNth"]] == list("23456789")


@needs_node
def test_the_palette_searches_labels_and_opens_and_closes_cleanly(run):
    px = run["scenarios"]["palette"]
    assert px["searchXml"] == ["export", "open"]          # kirjainkoolla ei väliä
    assert px["searchTwoWords"] == ["export"]              # kaikki sanat osuvat
    assert px["searchNone"]["rows"] == [] and px["searchNone"]["text"] == "No matches"
    assert px["searchEmptyCount"] == 9
    assert px["toggleCloses"] and px["toggleFocusBack"]
    assert px["escCloses"] and px["escPrevented"] and px["escFocusBack"]


@needs_node
def test_enter_runs_row_one_and_option_digits_run_the_rest(run):
    """Enter ajaa rivin 1, Option+2…9 seuraavat, myös hakukentästä."""
    px = run["scenarios"]["palette"]
    assert px["enter"] == {"exports": 1, "opens": 0, "closed": True, "focusBack": True}
    # Macissa ⌥2 antaa e.key:ksi «™»: numero luetaan fyysisestä näppäimestä.
    assert px["optionDigit"]["opens"] == 1 and px["optionDigit"]["closed"]
    assert px["optionDigit"]["prevented"]
    assert px["missingRow"] == {"stillOpen": True, "calls": 0}
    assert px["click"] == {"closed": True, "opens": 1}


@needs_node
def test_the_palette_is_modal_and_does_not_leak_its_keys(run):
    px = run["scenarios"]["palette"]
    assert px["pageKeysBlocked"], "⌘E ajoi paletin ollessa auki"
    assert px["sheetStayedClosed"] and not px["questionPrevented"], "? on tekstiä haussa"
    assert px["closedKeysQuiet"] == {"Enter": False, "™": False, "Escape": False}
    assert px["closedStillClosed"]
    assert px["fromSheet"] == {"sheetClosed": True, "paletteOpen": True}
    assert px["imeEnter"] == {"exports": 0, "stillOpen": True}


@needs_node
def test_the_palette_follows_the_language(run):
    px = run["scenarios"]["palette"]["langSwitch"]
    assert px["open"] and px["fi"] != px["en"]
    assert "Vie XML" in px["fi"] and "Export XML" in px["en"]
    assert px["placeholder"] == "Type a command…"


def test_the_palette_dialog_is_in_the_page_and_the_strings_exist_in_both_languages():
    index = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="command-palette"' in index
    i18n = (STATIC / "i18n.js").read_text(encoding="utf-8")
    for key in ("keys.palette", "keys.paletteRun", "keys.paletteNth", "keys.paletteClose",
                "keys.group.palette", "palette.title", "palette.placeholder", "palette.empty"):
        assert i18n.count(f"'{key}':") == 2, key
