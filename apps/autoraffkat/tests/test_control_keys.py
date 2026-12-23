"""Näppäimet Selkeän sääntöjen mukaan (Commands, How to choose a key)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).parent
STATIC = TESTS.parent / "src" / "autoraffkat" / "server" / "static"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node puuttuu")


@pytest.fixture(scope="module")
def run():
    done = subprocess.run(["node", str(TESTS / "ui_control_keys.js"), str(STATIC)],
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr or done.stdout
    return json.loads(done.stdout)


def test_shots_change_with_arrows_and_the_old_keys_still_work(run):
    """[ ja ] vaativat Optionin tai AltGr:n pohjoismaisella näppäimistöllä."""
    assert run["page"] == ["shotPrev", "shotNext", "shotPrev", "shotNext", "framePrev", "play"]
    assert run["shotCombos"] == [["ArrowUp", "["], ["ArrowDown", "]"]]


def test_no_command_has_only_a_key_a_nordic_keyboard_hides(run):
    hidden = set("[]\\/={}@|~")
    assert [name for name, keys in run["bare"] if keys and set(keys) <= hidden] == []


def test_a_focused_slider_or_tab_keeps_its_arrows(run):
    assert run["slider"] == run["tab"] == [None] * 4
    assert run["sliderShift"] is None
    # Muut näppäimet kuuluvat yhä sovellukselle.
    assert run["others"] == ["play", "markIn", "export"]
    assert run["buttonArrow"] == "framePrev"


def test_space_presses_a_button_reached_by_keyboard_but_plays_after_a_click(run):
    assert run["spaceKeyboard"] == [None] * 3
    assert run["spaceAfterClick"] == "play"
