"""``--deliver``: the finished file beside the WAV, and what a host hears of it.

The encoding and the checks are ``speechmix.delivery``'s and tested there; this
is the wiring: the flags, the events, and that nothing changes without them.
"""

from __future__ import annotations

import json
import re

import pytest
import soundfile as sf
from test_events import _events
from test_stems_folder import _folder

from automixer import cli_mix, events
from speechmix import delivery


@pytest.fixture(autouse=True)
def _events_off_afterwards():
    yield
    events.enable(False)


@pytest.fixture
def folder(tmp_path):
    return _folder(tmp_path, bed=False)


@pytest.fixture
def chapters(folder):
    """Beside ``tracks.json``, where kuulas puts it so it travels with the stems."""
    path = folder / "chapters.json"
    path.write_text(json.dumps({"version": "1.2.0", "chapters": [
        {"startTime": 0, "title": "Alku"}, {"startTime": 20.5, "title": "Pääasia"}]}))
    return path


def _main(monkeypatch, *args):
    monkeypatch.setattr("sys.argv", ["automixer", *map(str, args)])
    cli_mix.main()


def test_the_finished_files_lie_beside_the_mix(folder, chapters, tmp_path, monkeypatch, capsys):
    # Only the last suffix changes: kuulas mixes to "X.partial.wav" and renames.
    out = tmp_path / "out.partial.wav"
    _main(monkeypatch, folder, "-o", out, "--events", "--chapters", chapters,
          "--deliver", "mp3", "--deliver", "m4a", "--deliver-kbps", 128)
    got = _events(capsys.readouterr().out)
    made = [e for e in got if e["event"] == "delivered"]
    assert [(e["path"], e["format"], e["ok"]) for e in made] == [
        (str(tmp_path / "out.partial.mp3"), "mp3", True), (str(tmp_path / "out.partial.m4a"), "m4a", True)]
    assert [c["name"] for c in made[0]["checks"]] == [
        "decodes", "length", "rate", "channels", "audible", "chapters"]
    assert all(set(c) == {"name", "ok", "detail"} for e in made for c in e["checks"])
    assert "error" not in made[0]
    assert got[-1]["event"] == "done" and got[-1]["path"] == str(out)
    percents = [e["percent"] for e in got if e["event"] == "progress"]
    assert percents == sorted(percents) and percents[-1] == 100
    assert sf.info(out).duration == pytest.approx(40.0)


def test_a_failed_delivery_is_told_and_the_mix_still_finishes(
    folder, tmp_path, monkeypatch, capsys
):
    def fails(*_args, **_kwargs):
        raise delivery._Failed("no room for it")

    monkeypatch.setattr(delivery, "_encode", fails)
    out = tmp_path / "out.wav"
    _main(monkeypatch, folder, "-o", out, "--events", "--deliver", "mp3")
    text = capsys.readouterr().out
    got = _events(text)
    (made,) = [e for e in got if e["event"] == "delivered"]
    assert (made["ok"], made["path"], made["checks"], made["error"]) == (
        False, None, [], "no room for it")
    assert got[-1]["event"] == "done" and out.exists()
    assert "out.mp3 was not delivered: no room for it" in text
    assert not (tmp_path / "out.mp3").exists()


def test_without_the_flag_there_is_only_the_mix(folder, tmp_path, monkeypatch, capsys):
    _main(monkeypatch, folder, "-o", tmp_path / "out.wav", "--events")
    assert "delivered" not in capsys.readouterr().out
    assert not [p for p in tmp_path.iterdir() if p.suffix in (".mp3", ".m4a", ".flac")]


def test_a_chapter_after_the_end_stops_before_the_work(folder, tmp_path, monkeypatch, capsys):
    late = tmp_path / "late.json"
    late.write_text('{"chapters": [{"startTime": 400, "title": "Liian myöhään"}]}')
    with pytest.raises(SystemExit) as stop:
        _main(monkeypatch, folder, "-o", tmp_path / "out.wav", "--deliver", "mp3",
              "--chapters", late)
    assert stop.value.code == 1
    assert "Liian myöhään" in capsys.readouterr().out
    assert not (tmp_path / "out.wav").exists()


@pytest.mark.parametrize(
    ("flags", "why"),
    [
        (["--chapters", "CHAPTERS"], "need --deliver"),
        (["--deliver-kbps", "128"], "need --deliver"),
        (["--deliver", "mp3", "--deliver-kbps", "9"], "32-320"),
        (["--deliver", "mp3", "--chapters", "BAD"], r"bad\.json"),
        (["--deliver", "flac", "-o", "FLAC"], "over itself"),
        (["--deliver", "ogg"], "invalid choice"),
    ],
)
def test_a_wrong_flag_stops_before_the_work(
    folder, chapters, tmp_path, monkeypatch, capsys, flags, why
):
    bad = tmp_path / "bad.json"
    bad.write_text("[]")
    names = {"CHAPTERS": chapters, "BAD": bad, "FLAC": tmp_path / "out.flac"}
    with pytest.raises(SystemExit) as stop:
        _main(monkeypatch, folder, *(names.get(f, f) for f in flags))
    assert stop.value.code == 2
    assert re.search(why, capsys.readouterr().err)


def test_loose_files_cannot_be_delivered(tmp_path, monkeypatch, capsys):
    with pytest.raises(SystemExit) as stop:
        _main(monkeypatch, tmp_path / "a.wav", "--deliver", "mp3")
    assert stop.value.code == 2
    assert "kuulas folder or a Hindenburg session" in capsys.readouterr().err
