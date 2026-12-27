"""Muutos näkyy siinä mikä muuttui (Selkeä, Motion ja Feedback)."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).parent
STATIC = HERE.parent / "src" / "autoraffkat" / "server" / "static"
CSS = re.sub(r"/\*.*?\*/", "", (STATIC / "style.css").read_text(encoding="utf-8"), flags=re.S)


@pytest.mark.skipif(shutil.which("node") is None, reason="node puuttuu")
def test_what_changed_is_found_and_named():
    done = subprocess.run(["node", str(HERE / "ui_feedback.js"), str(STATIC)],
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr or done.stdout
    assert "feedback ok" in done.stdout


def test_transitions_use_selkeas_times_and_curves():
    for value in re.findall(r"transition:\s*([^;}]+)", CSS):
        if value.strip() == "none":
            continue
        for part in value.split(","):
            assert re.fullmatch(r"\S+ var\(--dur-[a-z]+\) var\(--ease-[a-z]+\)", part.strip()), value


def test_keyframes_never_move_the_layout():
    """Vain transform, opacity ja leikkauspolku: leveys tai marginaali laskisi asettelun uusiksi."""
    allowed = {"transform", "opacity", "clip-path"}
    blocks = re.findall(r"@keyframes ([\w-]+) \{((?:[^{}]*\{[^{}]*\})+)\s*\}", CSS)
    assert blocks
    for name, body in blocks:
        for step in re.findall(r"\{([^{}]*)\}", body):
            for prop in re.findall(r"([a-z-]+)\s*:", step):
                assert prop in allowed, (name, prop)
    assert not re.search(r"transition:[^;}]*\b(?:width|height|margin|left|top)\b", CSS)


def test_a_pressed_button_looks_pressed():
    assert re.search(r"button:active:not\(:disabled\)[^{]*\{[^}]*var\(--surface-active\)", CSS)


def test_every_new_animation_stops_with_reduced_motion():
    calm = "".join(re.findall(r"@media \(prefers-reduced-motion: reduce\) \{((?:[^{}]*\{[^{}]*\})+)\s*\}", CSS))
    for selector in (".shot-flash", ".toast", ".leave-strip", ".gap-closing", ".progress-fill", "button"):
        assert selector in calm, selector


def test_the_sticky_heading_stays_above_the_flash():
    """Välähdys tekee soluista sijoitettuja, ja ne piirtyisivät muuten otsikkorivin päälle."""
    assert re.search(r"\bth \{[^}]*z-index: 1;", CSS)


def test_every_picture_in_the_styles_is_a_file_the_page_may_load():
    """Sivun suojakäytäntö sallii kuvat vain sovellukselta itseltään: ``data:``-nuoli
    valikossa oli kadonnut versiosta 2026.12.25.1 (headless Chrome, 2026-12-27)."""
    urls = re.findall(r"url\(\"?([^\")]+)", CSS)
    assert urls
    for url in urls:
        assert url.startswith("/static/"), url[:60]
        assert (STATIC / url.removeprefix("/static/")).is_file(), url
