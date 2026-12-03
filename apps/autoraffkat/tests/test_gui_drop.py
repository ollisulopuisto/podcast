"""Ikkunaan pudotetut tiedostot: lajittelu mediaksi, projektiksi tai tuntemattomaksi."""

from pathlib import Path

from autoraffkat import gui

APP_JS = (
    Path(__file__).resolve().parents[1]
    / "src" / "autoraffkat" / "server" / "static" / "app.js"
)


def event(*entries):
    """pywebviewin DOM-pudotustapahtuma: ``pywebviewFullPath`` on oikea polku."""
    return {"dataTransfer": {"files": [dict(e) for e in entries]}}


def test_every_dropped_media_file_is_kept_in_order_with_its_real_path():
    plan = gui.classify_drop(event(
        {"name": "a.mov", "pywebviewFullPath": "/v/a.mov"},
        {"name": "b.WAV", "pywebviewFullPath": "/v/b.WAV"},
        {"name": "c.m4a", "pywebviewFullPath": "/x/c.m4a"},
    ))
    assert plan["media"] == ["/v/a.mov", "/v/b.WAV", "/x/c.m4a"]
    assert plan["project"] is None and plan["unsupported"] == []


def test_a_project_file_is_routed_to_the_project_opener():
    plan = gui.classify_drop(event({"name": "p.fcpxml", "pywebviewFullPath": "/p/p.fcpxml"}))
    assert plan["project"] == "/p/p.fcpxml"
    assert plan["media"] == []
    bundle = gui.classify_drop(event({"name": "q.fcpxmld", "pywebviewFullPath": "/p/q.fcpxmld"}))
    assert bundle["project"] == "/p/q.fcpxmld"


def test_any_ffmpeg_container_goes_to_media_and_unresolved_files_are_named():
    plan = gui.classify_drop(event(
        {"name": "talk.mkv", "pywebviewFullPath": "/v/talk.mkv"},
        {"name": "clip.webm", "pywebviewFullPath": "/v/clip.webm"},
        {"name": "ghost.mp4"},
        {"name": "ok.mp4", "pywebviewFullPath": "/v/ok.mp4"},
    ))
    # ffprobe, not a suffix list, decides what is media.
    assert plan["media"] == ["/v/talk.mkv", "/v/clip.webm", "/v/ok.mp4"]
    # A file the native layer did not resolve is named, never guessed at.
    assert plan["unsupported"] == ["ghost.mp4"]


def test_the_resolved_path_decides_not_the_event_name():
    plan = gui.classify_drop(event({"name": "innocent.fcpxml", "pywebviewFullPath": "/v/real.mov"}))
    assert plan["project"] is None
    assert plan["media"] == ["/v/real.mov"]


def test_an_empty_or_malformed_event_is_a_quiet_no_op():
    for ev in ({}, {"dataTransfer": None}, {"dataTransfer": {"files": None}}):
        assert gui.classify_drop(ev) == {"media": [], "project": None, "unsupported": []}


def test_the_page_registers_a_handler_for_the_forwarded_plan():
    src = APP_JS.read_text(encoding="utf-8")
    assert "__autoraffkatDropped" in src
    assert "openMedia(" in src.split("__autoraffkatDropped", 1)[1]
