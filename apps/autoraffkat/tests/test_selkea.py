"""Selkeä-suunnittelujärjestelmän jaetut tarkistukset autoraffkatille.

Selkeän «Checking an app» -lista: slip kaataa rakennuksen eikä odota
katselmointia. Arvot tulevat ``selkea.css``:stä, joka on Selkeän
``tokens.css`` sellaisenaan (kopioitu, ei muokattu); ``style.css`` käyttää
vain sen semanttisia nimiä, ja vanhat nimet (``--bg``, ``--panel`` …) ovat
yhdessä lohkossa aliaksina ilman omia arvoja.
"""

from __future__ import annotations

import re
from pathlib import Path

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
    assert sizes <= {"12px", "13px", "14px", "17px", "24px", "inherit"}, sorted(sizes)
    weights = set(re.findall(r"font-weight:\s*([^;}]+)", CSS))
    assert weights <= {"400", "500", "600", "inherit"}, sorted(weights)


def test_no_uppercase_headings():
    assert "text-transform: uppercase" not in CSS


def test_the_page_loads_the_tokens_first_and_follows_the_system_appearance():
    for page in ("index.html", "trailer.html"):
        html = (STATIC / page).read_text(encoding="utf-8")
        assert html.index("/static/selkea.css") < html.index("/static/style.css"), page
        assert "/static/theme.js" in html, page
    theme = (STATIC / "theme.js").read_text(encoding="utf-8")
    assert "prefers-color-scheme" in theme and "data-theme" in theme.replace("dataset.theme", "data-theme")


def test_the_accent_follows_the_system_with_teal_as_the_fallback():
    block = CSS[CSS.index("@supports (color: AccentColor)"):]
    for name in ("--accent", "--accent-text", "--text-on-accent", "--accent-subtle", "--focus-ring"):
        assert name in block.split("}", 2)[0] + block.split("}", 2)[1], name
    assert "AccentColorText" in block


def test_text_and_content_colours_pass_contrast_in_both_themes():
    for theme in ("light", "dark"):
        t = _tokens(theme)
        for foreground in ("text", "text-secondary", "accent-text", "warn-text", "danger-text", "ok-text"):
            for ground in ("surface-app", "surface-panel", "surface-raised"):
                assert _contrast(t[foreground], t[ground]) >= 4.5, (theme, foreground, ground)
        # Sisältövärit (puhujat, kamerat) ovat graafisia merkkejä: 3:1.
        for n in range(5):
            assert _contrast(t[f"track-{n}-wave"], t["surface-lane"]) >= 3.0, (theme, n)
