"""Selkeä-suunnittelujärjestelmän jaetut tarkistukset autoraffkatille.

Selkeän «Checking an app» -lista: slip kaataa rakennuksen eikä odota
katselmointia. Arvot tulevat ``selkea.css``:stä, joka on Selkeän
``tokens.css`` sellaisenaan (kopioitu, ei muokattu); ``style.css`` käyttää
vain sen semanttisia nimiä, ja vanhat nimet (``--bg``, ``--panel`` …) ovat
yhdessä lohkossa aliaksina ilman omia arvoja.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "src" / "autoraffkat" / "server" / "static"
CSS = (STATIC / "style.css").read_text(encoding="utf-8")
TOKENS = (STATIC / "selkea.css").read_text(encoding="utf-8") if (STATIC / "selkea.css").exists() else ""

ALIAS_START, ALIAS_END = "/* selkea-aliases:start */", "/* selkea-aliases:end */"

#: Rivit joiden kirjaimellinen väri on perusteltu: kuvan päälle piirretyt
#: kehykset ja mustat reunat näkyvät mille tahansa kuvalle, teemasta riippumatta.
EXEMPT = "exempt:"


def _without_aliases(css: str) -> str:
    start, end = css.index(ALIAS_START), css.index(ALIAS_END)
    return css[:start] + css[end + len(ALIAS_END):]


def _tokens(theme: str) -> dict[str, str]:
    """Teeman värit ``selkea.css``:stä; vaalea on ``:root``, tumma ``[data-theme="dark"]``."""
    selector = '[data-theme="dark"]' if theme == "dark" else ":root, [data-theme=\"light\"]"
    block = TOKENS[TOKENS.index(selector):]
    block = block[: block.index("}")]
    return dict(re.findall(r"--([a-z0-9-]+): *(#[0-9a-fA-F]{6})\b", block))


def _luminance(colour: str) -> float:
    r, g, b = (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))

    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def _contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_the_tokens_are_selkeas_own_file_with_both_themes():
    assert TOKENS.startswith("/* Selkeä — generated from tokens.json */")
    assert '[data-theme="dark"]' in TOKENS and '[data-theme="light"]' in TOKENS


def test_old_names_are_aliases_of_semantic_tokens_and_hold_no_value():
    block = CSS[CSS.index(ALIAS_START):CSS.index(ALIAS_END)]
    declarations = re.findall(r"(--[a-z0-9-]+):\s*([^;]+);", block)
    assert declarations, "the alias block is empty"
    for name, value in declarations:
        assert re.fullmatch(r"var\(--[a-z0-9-]+\)", value.strip()), (
            f"{name}: {value} — an alias points at a token, it holds no value of its own"
        )
        assert value.strip()[6:-1] in _tokens("light"), f"{name} points at a token Selkeä does not have"


def test_no_colour_literals_outside_the_token_files():
    offenders = []
    for number, line in enumerate(_without_aliases(CSS).splitlines(), 1):
        if EXEMPT in line:
            continue
        code = re.sub(r"/\*.*?\*/", "", line)
        if re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", code):
            offenders.append(f"{number}: {line.strip()[:90]}")
    assert not offenders, "colour literals:\n" + "\n".join(offenders)


def test_radii_come_from_the_scale():
    allowed = {"0", "2px", "4px", "6px", "10px", "999px", "50%", "inherit"}
    bad = []
    for value in re.findall(r"border-radius:\s*([^;}]+)", CSS):
        for part in value.split():
            if part not in allowed and not part.startswith("var(--radius-"):
                bad.append(value.strip())
    assert not bad, f"radii off the scale (2, 4, 6, 10, pill): {sorted(set(bad))}"


def test_shadows_are_the_two_tokens_and_focus_rings_are_outlines():
    for value in re.findall(r"box-shadow:\s*([^;}]+)", CSS):
        ring = re.fullmatch(r"0 0 0 \d+px var\(--[a-z-]+\)", value.strip())
        assert ring or value.strip() in ("var(--shadow-raised)", "var(--shadow-dialog)"), value


def test_type_sizes_and_weights_are_on_the_scale():
    sizes = set(re.findall(r"font-size:\s*([^;}]+)", CSS))
    # Lyhenne ``font:`` kiertäisi asteikon (istumalaatikon 11 px, 2026-12-23).
    for value in re.findall(r"\bfont:\s*([^;}]+)", CSS):
        sizes |= set(re.findall(r"[\d.]+px", value))
    assert sizes <= {"12px", "13px", "14px", "17px", "24px", "inherit"}, sorted(sizes)
    weights = set(re.findall(r"font-weight:\s*([^;}]+)", CSS))
    assert weights <= {"400", "500", "600", "inherit"}, sorted(weights)


def test_no_uppercase_headings():
    assert "text-transform: uppercase" not in CSS


def test_no_gradients_emoji_exclamation_marks_or_model_names():
    offenders = [line.strip() for line in CSS.splitlines()
                 if "gradient(" in line and EXEMPT not in line]
    assert not offenders, offenders
    strings = (STATIC / "i18n.js").read_text(encoding="utf-8")
    code = re.sub(r"/\*.*?\*/|^\s*//.*$", "", strings, flags=re.S | re.M)
    assert not re.findall("[\U0001F000-\U0001FAFF\u2600-\u26FF\u2705\u274C]", code)
    assert not re.findall(r"[a-zäö]!(?=['\s])", code)
    assert not re.findall(r"\b(?:GPT|OpenAI|Claude|Gemini|Whisper|pyannote)\b", code)


def test_the_focus_ring_is_one_global_rule():
    """Poikkeus vain siirtää renkaan reunan sisään, ettei leikkaava ryhmä katkaise sitä;
    piilotetun radion rengas piirretään sen näkyvälle tekstille."""
    code = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    rules = re.findall(r"([^{}]+)\{([^{}]*\boutline(?:-offset)?:[^{}]*)\}", code)
    found = {sel.strip(): " ".join(body.split()) for sel, body in rules}
    assert found == {
        ":focus-visible, .tabs input:focus-visible + span":
            "outline: 2px solid var(--focus-ring); outline-offset: 2px;",
        ".arow-open:focus-visible, .tabs input:focus-visible + span": "outline-offset: -2px;",
    }


def test_nothing_is_see_through_with_a_blur():
    """Selkeän Depth sallisi 60 %:n palkin sisällön päälle. Meillä palkeissa on lauseita
    ja alla videota: 60 % antaa tekstille pahimmillaan 3,2-3,8:1, kun raja on 4,5."""
    assert "backdrop-filter" not in CSS
    for selector in ("header", ".sheet-head", "th", ".sync-actions"):
        body = re.search(r"(?:^|\n)" + re.escape(selector) + r" \{([^}]*position: sticky[^}]*)\}", CSS).group(1)
        assert re.search(r"background: var\(--(?:bg|panel|surface-lane|surface-raised)\)", body), selector


def test_popovers_float_with_a_raised_surface_and_shadow():
    for selector in (".menu-items", ".export-dest-hint"):
        body = next(b for b in re.findall(re.escape(selector) + r" \{([^}]*)\}", CSS)
                    if "position: absolute" in b)
        assert "var(--surface-raised)" in body and "var(--shadow-raised)" in body, selector


def test_hidden_beats_every_display_rule():
    """``display: grid`` voittaisi pelkän attribuutin (Selkeä, Checking an app 10)."""
    assert re.search(r"\.hidden, \[hidden\] \{ display: none !important; \}", CSS)


def test_every_speaker_colour_of_the_palette_is_used():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    palette = re.search(r"const SPEAKER_COLORS = \[(.*?)\]", app).group(1)
    assert re.findall(r"--sp(\d)", palette) == [str(n) for n in range(6)]


def test_the_page_loads_the_tokens_first_and_follows_the_system_appearance():
    for page in ("index.html", "trailer.html"):
        html = (STATIC / page).read_text(encoding="utf-8")
        assert html.index("/static/selkea.css") < html.index("/static/style.css"), page
        assert "/static/theme.js" in html, page
    theme = (STATIC / "theme.js").read_text(encoding="utf-8")
    assert "prefers-color-scheme" in theme and "data-theme" in theme.replace("dataset.theme", "data-theme")


def test_the_accent_is_not_taken_raw_from_css():
    """Raaka AccentColor ei läpäise kontrastia (keltainen, oranssi); arvot laskee accent.js."""
    assert "AccentColor" not in CSS
    for page in ("index.html", "trailer.html"):
        html = (STATIC / page).read_text(encoding="utf-8")
        assert "/static/accent.js" in html, page


def _all_tokens(theme: str) -> dict[str, str]:
    selector = '[data-theme="dark"]' if theme == "dark" else ":root, [data-theme=\"light\"]"
    block = TOKENS[TOKENS.index(selector):]
    block = block[: block.index("}")]
    return {f"--{k}": v.strip() for k, v in re.findall(r"--([a-z0-9-]+): *([^;]+);", block)}


@pytest.fixture(scope="module")
def accents():
    if shutil.which("node") is None:
        pytest.skip("node puuttuu")
    themes = {name: _all_tokens(name) for name in ("light", "dark")}
    done = subprocess.run(
        ["node", str(Path(__file__).parent / "ui_accent.js"), str(STATIC), json.dumps(themes)],
        capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr or done.stdout
    return json.loads(done.stdout)


def test_every_mac_accent_passes_contrast_in_both_themes(accents):
    for theme, by_accent in accents["derived"].items():
        t = _tokens(theme)
        for accent, own in by_accent.items():
            where = (theme, accent)
            assert own["--accent-fill"] == accent, where
            for fill in ("--accent-fill", "--accent-fill-hover"):
                assert _contrast(own["--text-on-accent-fill"], own[fill]) >= 4.5, (*where, fill)
            assert _contrast(t["text"], own["--accent-subtle"]) >= 4.5, where
            for ground in ("surface-app", "surface-panel", "surface-raised"):
                assert _contrast(own["--accent-text"], t[ground]) >= 4.5, (*where, ground)
                assert _contrast(own["--accent"], t[ground]) >= 3.0, (*where, ground)
                assert _contrast(own["--focus-ring"], t[ground]) >= 3.0, (*where, ground)


def test_the_fallback_accent_gives_its_own_values_back(accents):
    for theme in ("light", "dark"):
        t = _all_tokens(theme)
        own = accents["derived"][theme][t["--accent"]]
        for name in ("--accent", "--accent-text", "--accent-subtle", "--focus-ring", "--selection-range"):
            assert own[name] == t[name], (theme, name)
    assert accents["garbage"] is None


def test_the_page_follows_the_accent_and_the_theme(accents):
    assert accents["light"]["--accent-fill"] == accents["dark"]["--accent-fill"] == "#ffcc00"
    assert accents["light"]["--accent"] != accents["dark"]["--accent"]
    # Yksi uudelleenpiirto kun väri vaihtuu, ei yhtään kun se on sama.
    assert accents["eventsAfterFirst"] == accents["eventsAfterSame"] == 1
    assert accents["cleared"] == {}


def test_text_and_content_colours_pass_contrast_in_both_themes():
    for theme in ("light", "dark"):
        t = _tokens(theme)
        for foreground in ("text", "text-secondary", "accent-text", "warn-text", "danger-text", "ok-text"):
            for ground in ("surface-app", "surface-panel", "surface-raised"):
                assert _contrast(t[foreground], t[ground]) >= 4.5, (theme, foreground, ground)
        # Sisältövärit (puhujat, kamerat) ovat graafisia merkkejä: 3:1.
        for n in range(6):
            assert _contrast(t[f"track-{n}-wave"], t["surface-lane"]) >= 3.0, (theme, n)
