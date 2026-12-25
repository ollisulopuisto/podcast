"""Vaimennuksen toistuva työ: purut, sanojen luku ja levyhaut lasketaan, ei ajoiteta."""

from __future__ import annotations

import random
from collections import Counter

import numpy as np
import pytest

from nhsx.read import FileInfo, RegionInfo, Word
from podcastmagic import nhsx
from podcastmagic.silence import detect
from podcastmagic.silence import run as runner
from podcastmagic.silence.presets import Settings

RATE = 16000
SECONDS = 60


class _Quiet:
    """Etenemä jota kukaan ei katso."""

    def check(self):
        pass

    def log(self, _message):
        pass

    def step(self, *_args, **_kwargs):
        pass

    def fraction(self, _value):
        pass


@pytest.fixture
def cut_session(tmp_path, monkeypatch):
    """Kolme raitaa leikattuna 30 alueeseen, joka toinen alun alueista vaiti."""
    names = ("a", "b", "c")
    words = "".join(f'<w s="{t / 2:.3f}" l="0.300" sp="UU">sana</w>' for t in range(SECONDS * 2))
    pool = "".join(
        f'<File Id="{n}" Name="{n}.wav" Path="{n}.wav">'
        f"<Transcription><p>{words}</p></Transcription></File>" for n in names)
    tracks = "".join(
        f'<Track Name="{n}">' + "".join(
            f'<Region Ref="{n}" Start="{i * 2:.3f}" Length="2.000" Offset="{i * 2:.3f}"'
            + (' Muted="True"' if i % 3 != k and i < 20 else "") + "/>" for i in range(30))
        + "</Track>" for k, n in enumerate(names))
    path = tmp_path / "jakso.nhsx"
    path.write_text(f'<Session><AudioPool Path="">{pool}</AudioPool>'
                    f"<Tracks>{tracks}</Tracks></Session>", encoding="utf-8")
    rng = np.random.default_rng(5)
    audio = {}
    for k, name in enumerate(names):
        (tmp_path / f"{name}.wav").write_bytes(b"")
        level = np.where(np.arange(RATE * SECONDS) // (2 * RATE) % 3 == k, 0.2, 0.01)
        audio[str(tmp_path / f"{name}.wav")] = (
            rng.normal(0, 1, RATE * SECONDS) * level * 32767).clip(-32768, 32767).astype(np.int16)
    decoded = Counter()

    def decode(target):
        decoded[str(target)] += 1
        return audio[str(target)]

    monkeypatch.setattr(detect.audio_io, "decode_pcm", decode)
    return path, decoded


@pytest.mark.parametrize("settings", [Settings(rms=True), Settings(rms=True, learn=True)])
def test_every_file_is_decoded_once(cut_session, settings):
    """Kahden tiedoston katto purki kolmen raidan istunnon joka kierroksella
    uudestaan: tunnin raidoilla 6 purkua (opitulla kynnyksellä 8) kolmen sijaan."""
    path, decoded = cut_session
    result = runner.run(str(path), settings, _Quiet())
    assert result["written"]
    assert sorted(decoded.values()) == [1, 1, 1]


def test_nothing_is_decoded_when_there_is_nothing_to_learn(cut_session):
    path, decoded = cut_session
    path.write_text(path.read_text(encoding="utf-8").replace(' Muted="True"', ""),
                    encoding="utf-8")
    with pytest.raises(RuntimeError, match="yhtään käsin vaimennettua"):
        runner.run(str(path), Settings(rms=True, learn=True), _Quiet())
    assert not decoded


def test_the_words_are_not_read_again_for_every_region(cut_session, monkeypatch):
    path, _decoded = cut_session
    reads = Counter()
    real = FileInfo.words

    def counting(self):
        reads[self.id] += 1
        return real(self)

    monkeypatch.setattr(FileInfo, "words", counting)
    runner.run(str(path), Settings(rms=True, learn=True), _Quiet())
    assert max(reads.values()) <= 5, "30 aluetta ei saa tarkoittaa 30:tä lukua"


def test_a_missing_file_is_searched_once_per_pass(cut_session, monkeypatch):
    """Puuttuvaa tiedostoa haetaan koko kansiopuusta, verkkolevyllä sekunteja."""
    path, _decoded = cut_session
    (path.parent / "b.wav").unlink()
    searches = Counter()
    real = detect.locate

    def counting(session, info, extra_dir=""):
        searches[info.id] += 1
        return real(session, info, extra_dir)

    monkeypatch.setattr(detect, "locate", counting)
    runner.run(str(path), Settings(rms=True), _Quiet())
    assert searches["b"] <= 2, "kerran vuotovertailussa ja kerran raidan omalla kierroksella"


def test_the_words_of_a_region_are_the_same_as_by_reading_them_all(monkeypatch):
    rng = random.Random(8)
    nan = float("nan")
    lists = [[], [nan], [3.0], [1.0, nan, 2.0], [5.0, 1.0, 3.0]]
    lists += [sorted(rng.choice((rng.uniform(0, 20), rng.randrange(20))) for _ in range(40))
              for _ in range(20)]
    for starts in lists:
        words = [Word("x", s, 0.4) for s in starts]
        session = nhsx.Session(path="x", files=[FileInfo("1", "a", "a")])
        monkeypatch.setattr(FileInfo, "words", lambda _self, words=words: words)
        files = detect.SessionFiles(session)
        for _ in range(40):
            region = RegionInfo("1", rng.uniform(0, 5), rng.choice((0.0, 2.0, 7.5)),
                                rng.choice((0.0, 3.0, 12.0, nan)))
            expected = []
            for word in words:
                if word.start < region.offset or word.start >= region.offset + region.length:
                    continue
                start = region.start + (word.start - region.offset)
                end = min(region.end, start + word.length)
                if end > start or start != start:
                    expected.append((word, start, end))
            got = [(w, a, b) for w, _info, a, b in detect.region_words(files, region)]
            assert repr(got) == repr(expected)


def test_the_cache_keeps_to_its_limit_and_always_holds_the_last_file(monkeypatch):
    monkeypatch.setattr(detect.audio_io, "decode_pcm", lambda _p: np.zeros(500, np.int16))
    monkeypatch.setattr(detect.AudioCache, "LIMIT_BYTES", 2500)
    monkeypatch.setattr(detect.AudioCache, "DECODERS", 2)
    cache = detect.AudioCache()
    for name in "abcd":
        assert cache.get(name) is not None
    assert list(cache._data) == ["c", "d"]
    ahead = detect.AudioCache()
    ahead.load("abcdef")
    assert list(ahead._data) == ["a", "b"], "puolet katosta täynnä, loput haettaessa"
    with ahead.unbounded():
        ahead.load("abcdef")
        assert len(ahead._data) == 6
    assert list(ahead._data) == ["e", "f"]
    monkeypatch.setattr(detect.AudioCache, "LIMIT_BYTES", 10)
    tight = detect.AudioCache()
    assert tight.get("a") is tight.get("a")
