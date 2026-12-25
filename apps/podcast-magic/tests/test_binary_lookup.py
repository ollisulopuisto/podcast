"""ffmpegin haku: sääntö on yksi ja se asuu ``speechmix``issä, virhe on oma."""

from __future__ import annotations

import pytest

from podcastmagic import binaries
from podcastmagic.nhsx import render
from speechmix import binaries as shared


def test_the_search_rule_is_the_shared_one(monkeypatch):
    monkeypatch.setattr(shared, "get_binary_path", lambda name: f"/found/{name}")
    assert binaries.get_binary_path("ffmpeg") == "/found/ffmpeg"
    assert binaries.has_binary("ffmpeg") is True


def test_a_missing_ffmpeg_is_not_a_missing_file(monkeypatch):
    """``speechmix``in virhe on myös ``FileNotFoundError``, ja miksaus nielee
    ``OSError``it leikekohtaisesti. Sellaisenaan läpi päästettynä puuttuva
    ffmpeg olisi hiljainen tyhjä tiedosto eikä virhe."""
    monkeypatch.setattr(shared.shutil, "which", lambda _name: None)
    assert binaries.has_binary("ffmpeg") is False
    with pytest.raises(binaries.MissingBinary, match="brew install ffmpeg") as caught:
        render.decode_command("x.wav", 0.0, 1.0, 48000)
    assert not isinstance(caught.value, OSError)
