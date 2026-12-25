"""The finished file: encoded, chaptered, reopened, and only then given its name.

Real ffmpeg, real files. What is tested is the promise to the listener: a file
under the final name has been decoded to its end and has the chapters it was
given, and a delivery that failed has left nothing behind and touched nothing.
"""

from __future__ import annotations

import json
import subprocess
import time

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
     ("audible", {"level": 0.0}), ("audible", {"level": 0.05})],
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

    def late(chapters, seconds):
        return real(tuple(Chapter(c.start + 0.1, c.title) for c in chapters), seconds)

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


# ---- tags ----------------------------------------------------------------------

TAGS = {"title": "Jakso 12: ääni = raha; #1", "artist": "日本", "album": "Ohjelma",
        "album_artist": "Tekijät", "comment": "Kaksi\nriviä", "genre": "Podcast"}


@pytest.mark.parametrize("kind", delivery.FORMATS)
@pytest.mark.parametrize("chapters", [(), CHAPTERS])
def test_the_tags_are_in_the_file_with_and_without_chapters(wav, kind, chapters):
    target = wav.with_suffix(f".{kind}")
    result = deliver(wav, target, chapters, tags=TAGS)
    assert result.ok, result
    assert _checks(result)["tags"] is True
    assert _tags(target).items() >= TAGS.items()
    assert [title for _, title in _probe(target)] == [c.title for c in chapters]


def _tags(path):
    found = subprocess.run(
        [get_binary_path("ffprobe"), "-v", "error", "-show_entries", "format_tags",
         "-of", "json", str(path)], capture_output=True, check=True)
    return {k.lower(): v for k, v in json.loads(found.stdout)["format"].get("tags", {}).items()}


@pytest.mark.parametrize("kind", delivery.FORMATS)
def test_chapters_do_not_drop_what_the_mix_already_said(wav, kind):
    named = wav.with_name("named.wav")
    subprocess.run([get_binary_path("ffmpeg"), "-v", "error", "-i", str(wav), "-metadata",
                    "title=From the mix", "-c", "copy", str(named)], check=True)
    target = wav.with_suffix(f".{kind}")
    assert deliver(named, target, CHAPTERS, tags={"album": "Ohjelma"}).ok
    assert _tags(target)["title"] == "From the mix"


def test_lost_tags_are_not_delivered(wav, tmp_path, monkeypatch):
    _replace_with(tmp_path, monkeypatch)
    _failed(deliver(wav, wav.with_suffix(".mp3"), tags={"title": "A"}), "tags", tmp_path, wav)


def test_a_tag_not_every_format_keeps_is_refused(wav):
    with pytest.raises(ValueError, match="mood"):
        deliver(wav, wav.with_suffix(".mp3"), tags={"mood": "x"})


def test_without_tags_there_is_no_tag_check(wav):
    assert "tags" not in _checks(deliver(wav, wav.with_suffix(".mp3")))


def test_an_empty_tag_is_left_out(wav):
    target = wav.with_suffix(".mp3")
    result = deliver(wav, target, tags={"title": " ", "album": ""})
    assert result.ok and "tags" not in _checks(result)


# ---- cancelling ------------------------------------------------------------------


@pytest.mark.parametrize("after", [0, 1, 3, 6])
def test_a_cancel_stops_the_work_and_leaves_nothing(tmp_path, after):
    source = _wav(tmp_path / "pitka.wav", seconds=120.0)
    target = source.with_suffix(".mp3")
    target.write_bytes(b"earlier")
    asked = iter([False] * after)
    with pytest.raises(delivery.Stopped):
        deliver(source, target, should_stop=lambda: next(asked, True))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["pitka.mp3", "pitka.wav"]
    assert target.read_bytes() == b"earlier"


def test_a_cancel_kills_an_encoder_that_hangs(wav, tmp_path, monkeypatch):
    slow = tmp_path / "bin" / "ffmpeg"
    slow.parent.mkdir()
    slow.write_text("#!/bin/sh\nexec sleep 60\n")
    slow.chmod(0o755)
    real = delivery.get_binary_path
    begun = time.monotonic()
    monkeypatch.setattr(delivery, "get_binary_path",
                        lambda name: str(slow) if name == "ffmpeg" else real(name))
    monkeypatch.setattr(delivery, "_listen",
                        lambda *_a: delivery._Sound(RATE, 2, RATE, (-20.0, -20.0), ""))
    with pytest.raises(delivery.Stopped):
        deliver(wav, wav.with_suffix(".mp3"),
                should_stop=lambda: time.monotonic() - begun > 0.5)
    assert time.monotonic() - begun < 10


def test_a_caller_that_never_cancels_gets_its_file(wav):
    assert deliver(wav, wav.with_suffix(".mp3"), should_stop=lambda: False).ok


# ---- the level check -------------------------------------------------------------


@pytest.mark.parametrize(("kind", "kbps"), [("mp3", 32), ("mp3", 64), ("mp3", 96), ("m4a", 64)])
def test_noise_like_sound_is_not_refused_for_its_lost_treble(tmp_path, kind, kbps):
    """Applause, rain, white noise: a low bit rate takes the treble, and the file is right."""
    noise = np.random.default_rng(3).normal(0, 0.1, (RATE * 6, 2))
    source = tmp_path / "noise.wav"
    sf.write(source, noise, RATE, subtype="PCM_24")
    result = deliver(source, tmp_path / f"noise.{kind}", kbps=kbps)
    assert result.ok, result


def test_the_level_check_allows_what_the_packaged_encoder_loses():
    """The LAME in the packaged apps cuts more treble than Homebrew's, so the test
    above passed on every developer's Mac and in CI while the apps refused the file."""
    mix = (-20.0, -20.0)
    assert delivery._check_level((-29.8, -29.6), mix).ok
    assert not delivery._check_level((-33.0, -20.0), mix).ok


@pytest.mark.parametrize("channel", [0, 1])
def test_one_silent_channel_is_not_delivered(wav, tmp_path, monkeypatch, channel):
    def lose(partial):
        audio, rate = sf.read(wav)
        audio[:, channel] = 0
        other = partial.with_name("other.wav")
        sf.write(other, audio, rate, subtype="PCM_24")
        subprocess.run([get_binary_path("ffmpeg"), "-v", "error", "-y", "-i", str(other),
                        str(partial)], check=True)

    _encoder_that(lose, monkeypatch)
    _failed(deliver(wav, wav.with_suffix(".mp3")), "audible", tmp_path, wav)


def test_a_mix_with_one_channel_empty_on_purpose_is_delivered(tmp_path):
    audio, _ = sf.read(_wav(tmp_path / "a.wav"))
    audio[:, 1] = 0
    sf.write(tmp_path / "left.wav", audio, RATE, subtype="PCM_24")
    assert deliver(tmp_path / "left.wav", tmp_path / "left.mp3").ok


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
