"""Opittu puhuja (``silencelearn.Voice``) koko ajossa: istunto sisään, istunto ulos.

Kaksi mikkiä, joista toinen on ajettu kovalle: sen vuoto on kovempi kuin
toisen oma puhe toisella mikillä olisi, joten yhteinen desibeliraja erehtyy.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from test_calibrate import RATE, word

from podcastmagic import nhsx
from podcastmagic.jobs import Job, Progress
from podcastmagic.silence import calibrate
from podcastmagic.silence import run as runner
from podcastmagic.silence.detect import AudioCache
from podcastmagic.silence.presets import Settings

TURN = 2.0
SECONDS = 160
EDITED = 60.0
# Amplitudi [mikki][puhuja]: B:n mikki on hiljainen ja A:n mikki kova, joten
# B puhuessaan kuuluu A:n mikille 4 dB hiljempaa kuin omaansa.
HEARS = {"A": {"A": 0.4, "B": 0.05}, "B": {"A": 0.02, "B": 0.08}}


def speaker(turn: int) -> str:
    return "AB"[(turn * 7 // 3) % 2]


@pytest.fixture
def session(tmp_path, monkeypatch):
    turns = [(i * TURN, speaker(i)) for i in range(int(SECONDS / TURN))]
    rng = np.random.default_rng(4)
    arrays, files, tracks = {}, "", ""
    for number, name in enumerate("AB", 1):
        out = np.full(SECONDS * RATE, 0.0005, np.float32)
        words, regions = "", ""
        for start, who in turns:
            for k in range(4):
                s = start + 0.5 * k
                a, b = int(s * RATE), int((s + 0.4) * RATE)
                out[a:b] = HEARS[name][who] * 10 ** (rng.normal(0, 1.0) / 20)
                words += word(s, 0.4)
            if start < EDITED:
                # Yksi väärä merkintä: A:n puheenvuoro 8–10 s jätetty auki B:lle.
                muted = who != name and not (name == "B" and start == 8.0)
                regions += (f'<Region Ref="{number}" Start="{start}" Length="{TURN}" '
                            f'Offset="{start}"{" Muted=\"True\"" if muted else ""}/>')
        regions += (f'<Region Ref="{number}" Start="{EDITED}" Length="{SECONDS - EDITED}" '
                    f'Offset="{EDITED}"/>')
        files += (f'<File Id="{number}" Name="{name}.wav" Path="{name}.wav">'
                  f"<Transcription><p>{words}</p></Transcription></File>")
        tracks += f'<Track Name="{name}">{regions}</Track>'
        arrays[f"{name}.wav"] = (out * 32768).astype(np.int16)
        (tmp_path / f"{name}.wav").write_bytes(b"")
    path = tmp_path / "s.nhsx"
    path.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<Session Name="s"><AudioPool Path="">{files}</AudioPool><Tracks>{tracks}</Tracks></Session>""",
                    encoding="utf-8")
    monkeypatch.setattr("podcastmagic.silence.detect.audio_io.decode_pcm",
                        lambda p: arrays[Path(p).name])
    return path, turns


def _heard(path, name):
    track = next(t for t in nhsx.read(path).tracks if t.name == name)
    return [(r.start, r.end) for r in track.regions if r.elem.get("Muted") is None]


def _wrong(path, turns, name):
    """Puheenvuorot muokatun ajan jälkeen, joissa raita on väärässä tilassa."""
    heard = _heard(path, name)
    return [
        start for start, who in turns if start >= EDITED
        and any(a <= start + 0.2 < b for a, b in heard) != (who == name)
    ]


def _run(path, **options):
    settings = Settings(tail=0.0, gap=0.2, rms=True, **options)
    job = Job(id=0, module="s", label="t")
    return runner.run(str(path), settings, Progress(job))["written"], job


def test_the_rest_of_the_session_follows_the_speaker(session):
    path, turns = session
    written, _job = _run(path, learn=True)
    assert _wrong(written, turns, "A") == []
    assert _wrong(written, turns, "B") == []


def test_the_shared_limit_gets_the_same_session_wrong(session):
    """Mihin mallia tarvitaan: 6 dB:n kaista jättää B:n vuodon A:n raidalle."""
    path, turns = session
    written, _job = _run(path)
    assert _wrong(written, turns, "A")


def test_a_word_the_user_left_open_stays_even_against_the_model(session):
    path, _turns = session
    found = calibrate.calibrate(nhsx.read(path), AudioCache())["B"]
    assert found.voice is not None, found.voice_note
    # Malli itse pudottaisi 8–10 s: A puhuu, B kuulee vuodon.
    assert not found.voice.owns(20 * np.log10(0.02), {"A": 20 * np.log10(0.4)})
    written, _job = _run(path, learn=True)
    assert any(a <= 8.2 < b for a, b in _heard(written, "B"))


def test_it_works_with_the_leak_comparison_switched_off(session):
    path, turns = session
    written, _job = _run(path, learn=True, dominance=0.0)
    assert _wrong(written, turns, "A") == []


def test_an_unmeasured_track_keeps_its_words(session, tmp_path):
    (tmp_path / "B.wav").unlink()
    path, _turns = session
    written, _job = _run(path, learn=True)
    assert any(b > EDITED for _a, b in _heard(written, "B"))
