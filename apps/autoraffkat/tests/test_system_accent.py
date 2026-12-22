"""Järjestelmän korostusväri sivulle (Selkeä, Using the tokens)."""

import re
import sys

import pytest

from autoraffkat import gui
from autoraffkat.system_accent import system_accent


def test_off_macos_and_on_failure_there_is_no_accent():
    assert system_accent(platform="win32") is None
    assert system_accent(platform="darwin", appkit=object()) is None


@pytest.mark.skipif(sys.platform != "darwin", reason="needs AppKit")
def test_the_real_accent_is_a_hex_colour_and_the_page_can_ask_for_it():
    accent = gui.DesktopApi().system_accent()
    assert re.fullmatch(r"#[0-9a-f]{6}", accent)


def test_the_window_is_never_smaller_than_selkeas_minimum():
    assert gui.get_window_config()["min_size"] == (1024, 640)
