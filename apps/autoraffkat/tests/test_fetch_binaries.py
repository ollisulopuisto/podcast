"""Pakettiin päätyy vain se ffmpeg, jonka tarkistussumma on repossa."""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "fetch_binaries.py"
spec = importlib.util.spec_from_file_location("autoraffkat_fetch_binaries", SCRIPT)
fb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fb)


@pytest.fixture
def server(monkeypatch):
    """Palvelin jonka tiedostot täsmäävät: sisältö on tiedoston nimi."""
    asked, serves = [], {}

    def download(url, dest):
        name = url.rsplit("/", 1)[1]
        asked.append(name)
        dest.write_bytes(serves.get(name, name.encode()))

    monkeypatch.setattr(fb, "download_file", download)
    monkeypatch.setattr(fb, "SHA256", {
        name: hashlib.sha256(name.encode()).hexdigest() for name in fb.SHA256})
    monkeypatch.setattr(fb.platform, "machine", lambda: "arm64")
    return asked, serves


@pytest.mark.parametrize(("system", "slug", "suffix"), [
    ("darwin", "darwin-arm64", ""), ("windows", "win32-x64", ".exe")])
def test_both_tools_come_from_the_pinned_release(server, tmp_path, system, slug, suffix):
    asked, _ = server
    fb.fetch_binaries(system, tmp_path)
    assert asked == [f"ffmpeg-{slug}", f"ffprobe-{slug}"]
    assert (tmp_path / f"ffprobe{suffix}").read_bytes() == f"ffprobe-{slug}".encode()


@pytest.mark.parametrize("system", ["darwin", "windows"])
def test_a_changed_download_stops_the_build(server, tmp_path, system):
    _, serves = server
    serves.update(dict.fromkeys(fb.SHA256, b"changed"))
    with pytest.raises(SystemExit):
        fb.fetch_binaries(system, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_a_file_already_there_is_checked_too(server, tmp_path):
    # Käännös saa kansion välimuistista, eikä nimi todista sisältöä.
    asked, _ = server
    (tmp_path / "ffmpeg.exe").write_bytes(b"changed")
    (tmp_path / "ffprobe.exe").write_bytes(b"ffprobe-win32-x64")
    fb.fetch_binaries("windows", tmp_path)
    assert asked == ["ffmpeg-win32-x64"]
    assert (tmp_path / "ffmpeg.exe").read_bytes() == b"ffmpeg-win32-x64"
