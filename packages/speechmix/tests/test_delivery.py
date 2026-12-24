"""The finished file: encoded, chaptered, reopened, and only then given its name.

Real ffmpeg, real files. What is tested is the promise to the listener: a file
under the final name has been decoded to its end and has the chapters it was
given, and a delivery that failed has left nothing behind and touched nothing.
"""

from __future__ import annotations

import json
import subprocess

import numpy as np
import pytest
import soundfile as sf

from speechmix import delivery
from speechmix.binaries import get_binary_path
from speechmix.delivery import Chapter, deliver, read_chapters

RATE = 48000
SECONDS = 12.0
CHAPTERS = (
    Chapter(0.0, "Alku = ääni; #1"),
    Chapter(4.25, 'Kuka "maksaa"? \\ 日本'),
    Chapter(9.5, "Loppu"),
)


def _wav(path, seconds=SECONDS, rate=RATE, level=0.2):
    t = np.arange(int(seconds * rate)) / rate
    left = level * np.sin(2 * np.pi * 330 * t)
    sf.write(path, np.stack([left, 0.7 * left], axis=1), rate, subtype="PCM_24")
    return path


@pytest.fixture
def wav(tmp_path):
    return _wav(tmp_path / "jakso.wav")


def _checks(result):
    return {c.name: c.ok for c in result.checks}


def _probe(path):
    found = subprocess.run(
        [get_binary_path("ffprobe"), "-v", "error", "-show_chapters", "-of", "json", str(path)],
        capture_output=True, check=True,
    )
    return [(float(c["start_time"]), c["tags"]["title"])
            for c in json.loads(found.stdout)["chapters"]]


@pytest.mark.parametrize("kind", delivery.FORMATS)
def test_the_file_has_the_sound_and_the_chapters(wav, kind):
    before = wav.read_bytes()
    target = wav.with_suffix(f".{kind}")
    result = deliver(wav, target, CHAPTERS)
    assert result.ok, result
    assert (result.path, result.format, result.error) == (str(target), kind, None)
    assert _checks(result) == dict.fromkeys(
        ("decodes", "length", "rate", "channels", "audible", "chapters"), True)
    # Read back by ffprobe here too, not only by the module's own reader.
    got = _probe(target)
    assert [title for _, title in got] == [c.title for c in CHAPTERS]
    assert [start for start, _ in got] == pytest.approx([c.start for c in CHAPTERS], abs=0.002)
    assert wav.read_bytes() == before
    assert sorted(p.name for p in wav.parent.iterdir()) == sorted([wav.name, target.name])


@pytest.mark.parametrize("kind", delivery.FORMATS)
def test_a_first_chapter_after_the_start_keeps_its_time(wav, kind):
    target = wav.with_suffix(f".{kind}")
    assert deliver(wav, target, [Chapter(3.0, "A"), Chapter(8.0, "B")]).ok
    lead_in = [(0.0, delivery.LEAD_IN)] if kind == "m4a" else []
    assert _probe(target) == [*lead_in, (3.0, "A"), (8.0, "B")]


def test_without_chapters_there_is_no_chapter_check(wav):
    result = deliver(wav, wav.with_suffix(".mp3"))
    assert result.ok and "chapters" not in _checks(result)


def test_the_bitrate_is_the_one_asked_for(wav):
    small = deliver(wav, wav.with_name("a.mp3"), kbps=64)
    large = deliver(wav, wav.with_name("b.mp3"), kbps=192)
    assert small.ok and large.ok
    ratio = wav.with_name("b.mp3").stat().st_size / wav.with_name("a.mp3").stat().st_size
    assert ratio == pytest.approx(3.0, abs=0.3)


def test_a_rate_mp3_cannot_hold_becomes_one_it_can(tmp_path):
    source = _wav(tmp_path / "hires.wav", seconds=3.0, rate=96000)
    assert deliver(source, tmp_path / "hires.mp3").ok


def test_the_file_is_readable_by_others_like_any_new_file(wav):
    target = wav.with_suffix(".mp3")
    deliver(wav, target)
    assert target.stat().st_mode & 0o777 == wav.stat().st_mode & 0o777


# ---- failures ----------------------------------------------------------------


def _encoder_that(change, monkeypatch):
    """The real encoder, and then something goes wrong with what it wrote."""
    real = delivery._encode

    def encode(wav, partial, *args, **kwargs):
        real(wav, partial, *args, **kwargs)
        change(partial)

    monkeypatch.setattr(delivery, "_encode", encode)


def _failed(result, name, folder, wav):
    assert not result.ok and result.path is None
    assert _checks(result)[name] is False
    assert [p.name for p in folder.iterdir()] == [wav.name]


@pytest.mark.parametrize("kind", delivery.FORMATS)
def test_a_file_cut_short_is_not_delivered(wav, tmp_path, monkeypatch, kind):
    def cut(partial):
        data = partial.read_bytes()
        partial.write_bytes(data[: len(data) // 2])

    _encoder_that(cut, monkeypatch)
    result = deliver(wav, wav.with_suffix(f".{kind}"))
    assert not result.ok and result.path is None
    assert not all(_checks(result).values())
    assert [p.name for p in tmp_path.iterdir()] == [wav.name]


def _replace_with(tmp_path, monkeypatch, **other):
    def swap(partial):
        source = _wav(partial.with_name("other.wav"), **other)
        subprocess.run([get_binary_path("ffmpeg"), "-v", "error", "-y", "-i", str(source),
                        str(partial)], check=True)

    _encoder_that(swap, monkeypatch)


@pytest.mark.parametrize(
    ("name", "other"),
    [("length", {"seconds": SECONDS - 1}), ("rate", {"rate": 44100}),
     ("audible", {"level": 0.0}), ("audible", {"level": 0.1})],
)
def test_the_wrong_sound_is_not_delivered(wav, tmp_path, monkeypatch, name, other):
    _replace_with(tmp_path, monkeypatch, **other)
    _failed(deliver(wav, wav.with_suffix(".mp3")), name, tmp_path, wav)


def test_one_channel_instead_of_two_is_not_delivered(wav, tmp_path, monkeypatch):
    def mono(partial):
        subprocess.run([get_binary_path("ffmpeg"), "-v", "error", "-y", "-i", str(wav),
                        "-ac", "1", str(partial)], check=True)

    _encoder_that(mono, monkeypatch)
    _failed(deliver(wav, wav.with_suffix(".mp3")), "channels", tmp_path, wav)


def test_lost_chapters_are_not_delivered(wav, tmp_path, monkeypatch):
    _replace_with(tmp_path, monkeypatch)
    _failed(deliver(wav, wav.with_suffix(".mp3"), CHAPTERS), "chapters", tmp_path, wav)


def test_a_chapter_at_the_wrong_time_is_not_delivered(wav, tmp_path, monkeypatch):
    real = delivery._metadata

    def late(chapters, kind, seconds):
        return real(tuple(Chapter(c.start + 0.1, c.title) for c in chapters), kind, seconds)

    monkeypatch.setattr(delivery, "_metadata", late)
    _failed(deliver(wav, wav.with_suffix(".mp3"), CHAPTERS), "chapters", tmp_path, wav)


def test_a_failed_delivery_leaves_the_earlier_file_alone(wav, monkeypatch, tmp_path):
    target = wav.with_suffix(".mp3")
    target.write_bytes(b"last week's good file")
    _replace_with(tmp_path, monkeypatch, level=0.0)
    assert not deliver(wav, target).ok
    assert target.read_bytes() == b"last week's good file"


def test_a_good_delivery_replaces_the_earlier_file(wav):
    target = wav.with_suffix(".mp3")
    target.write_bytes(b"old")
    assert deliver(wav, target).ok
    assert target.stat().st_size > 1000


def test_a_source_that_cannot_be_read_is_an_answer_not_an_exception(tmp_path):
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"this is not audio")
    result = deliver(bad, tmp_path / "bad.mp3")
    assert (result.ok, result.path, result.checks) == (False, None, ())
    assert result.error


def test_a_missing_ffmpeg_is_an_answer_too(wav, monkeypatch):
    monkeypatch.setenv("PATH", "")
    result = deliver(wav, wav.with_suffix(".mp3"))
    assert not result.ok and "ffmpeg" in result.error


@pytest.mark.parametrize("target", ["jakso.wav", "jakso.ogg", "jakso"])
def test_an_unknown_format_is_refused(wav, target):
    with pytest.raises(ValueError, match="mp3, m4a, flac"):
        deliver(wav, wav.with_name(target))


def test_the_source_is_never_its_own_target(tmp_path):
    source = tmp_path / "a.flac"
    source.write_bytes(b"x")
    with pytest.raises(ValueError, match="itself"):
        deliver(source, source)
    assert source.read_bytes() == b"x"


def test_a_chapter_after_the_end_fails_the_delivery(wav):
    result = deliver(wav, wav.with_suffix(".mp3"), [Chapter(0, "A"), Chapter(SECONDS + 5, "B")])
    assert not result.ok and "B" in result.error


# ---- the chapters file ---------------------------------------------------------


def _json(tmp_path, value):
    path = tmp_path / "chapters.json"
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def _doc(*chapters):
    return {"version": "1.2.0", "chapters": list(chapters)}


def test_chapters_are_read_in_time_order(tmp_path):
    path = _json(tmp_path, _doc({"startTime": 60.5, "title": " Ääni\n kaksi "},
                                {"startTime": 0, "title": "Alku", "img": "x"}))
    assert read_chapters(path) == (Chapter(0.0, "Alku"), Chapter(60.5, "Ääni kaksi"))


def test_a_chapter_hidden_from_the_contents_is_left_out(tmp_path):
    """``toc: false`` is the standard's "do not show this one in the list"."""
    path = _json(tmp_path, _doc({"startTime": 0, "title": "A"},
                                {"startTime": 5, "toc": False}))
    assert read_chapters(path) == (Chapter(0.0, "A"),)


@pytest.mark.parametrize(
    "value",
    [[], {}, _doc(), {"chapters": "x"}, _doc("x"), _doc({"title": "A"}),
     _doc({"startTime": "0", "title": "A"}), _doc({"startTime": True, "title": "A"}),
     _doc({"startTime": -1, "title": "A"}), _doc({"startTime": float("nan"), "title": "A"}),
     _doc({"startTime": 0}), _doc({"startTime": 0, "title": "  "}),
     _doc({"startTime": 1, "title": "A"}, {"startTime": 1, "title": "B"})],
)
def test_a_malformed_file_is_refused_with_its_name(tmp_path, value):
    with pytest.raises(ValueError, match=r"chapters\.json"):
        read_chapters(_json(tmp_path, value))


def test_text_that_is_not_json_is_refused_with_its_name(tmp_path):
    path = tmp_path / "chapters.json"
    path.write_text("0:00 Alku", encoding="utf-8")
    with pytest.raises(ValueError, match=r"chapters\.json"):
        read_chapters(path)
