"""Pelkän äänen tilassa ääni lähtee puheen taajuudella: 16 kHz, mono, 16 bittiä, FLAC.

Whisper, VAD ja kohdistin purkavat äänen Colabissa joka tapauksessa 16 kHz:n monoksi
(``pipeline.DOWNMIX_RATE``, ``wordalign.RATE``), joten 48 kHz:n 24-bittisestä
WAVista lähti ennen turhaan noin viisinkertainen määrä tavuja (omistaja 2026-12-17:
"Lähetetään Take 1-Tuija.wav: 241 / 610 Mt").
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from colabtranscribe import driver, events
from colabtranscribe.options import RunOptions


def _click_wav(path: Path, rate: int = 48000, seconds: float = 2.0, at: float = 1.0,
               channels: int = 2, subtype: str = "PCM_24") -> Path:
    """Hiljaisuutta ja yksi selvä ääni kohdassa ``at``: siitä näkee, siirtyikö aika."""
    n = int(rate * seconds)
    x = np.zeros((n, channels), dtype="float32")
    start = int(rate * at)
    t = np.arange(int(rate * 0.05)) / rate
    x[start:start + len(t), :] = (0.5 * np.sin(2 * np.pi * 1000 * t))[:, None]
    sf.write(path, x, rate, subtype=subtype)
    return path


def _send(source: Path, monkeypatch) -> tuple[list[list[str]], list]:
    """Aja yksi puhesiirto väärennetyllä Colabilla; palauttaa komennot ja lähetetyt."""
    seen: list[list[str]] = []
    sent: list = []

    def fake_execute(command, log, timeout=None, **_):
        seen.append(command)
        if command[:2] == ["colab", "upload"]:
            info = sf.info(command[4])
            data, _rate = sf.read(command[4], dtype="float32")
            sent.append((info, data, Path(command[4]).stat().st_size))
        return 0

    monkeypatch.setattr(driver, "_execute_single", fake_execute)
    code = driver.run(
        [["speech-upload", "s", str(source), "/content/cache/k-16k/data.wav"]],
        lambda _: None,
    )
    assert code == 0
    return seen, sent


def test_the_audio_plan_sends_wavs_at_speech_rate(tmp_path):
    a = _click_wav(tmp_path / "Take 1-Tuija.wav")
    plan = driver.plan_audio_commands(RunOptions(source="audio", output_dir="o"), [str(a)])
    ups = [c for c in plan if c[0] == "speech-upload"]
    assert len(ups) == 1 and ups[0][2] == str(a)
    # Oma paikka välimuistissa: sama tiedosto täydellä taajuudella (.nhsx-tila) ei
    # saa löytää tätä kopiota.
    assert ups[0][3].endswith("-16k/data.wav")
    assert ups[0][3] != driver.cache_path(a)
    links = [c[-1] for c in plan if c[:2] == ["colab", "exec"] and "ln -f" in c[-1]]
    assert "'/content/input/Take 1-Tuija.wav'" in links[0]


def test_a_float_wav_goes_at_speech_rate_too(tmp_path):
    """32-bittinen liukuluku ei mahtunut häviöttömään FLACiin ja lähti sellaisenaan."""
    a = _click_wav(tmp_path / "f.wav", subtype="FLOAT")
    plan = driver.plan_audio_commands(RunOptions(source="audio", output_dir="o"), [str(a)])
    assert any(c[0] == "speech-upload" for c in plan)


def test_no_compress_sends_the_file_as_it_is(tmp_path):
    a = _click_wav(tmp_path / "a.wav")
    plan = driver.plan_audio_commands(
        RunOptions(source="audio", output_dir="o", compress=False), [str(a)]
    )
    assert not any(c[0] == "speech-upload" for c in plan)
    assert any(c[:2] == ["colab", "upload"] and c[4] == str(a) for c in plan)


def test_a_file_soundfile_cannot_read_is_sent_as_it_is(tmp_path):
    a = tmp_path / "a.m4a"
    a.write_bytes(b"not audio libsndfile knows")
    plan = driver.plan_audio_commands(RunOptions(source="audio", output_dir="o"), [str(a)])
    assert not any(c[0] == "speech-upload" for c in plan)


def test_the_sent_file_is_16_khz_mono_16_bit_flac_and_keeps_the_time(tmp_path, monkeypatch):
    src = _click_wav(tmp_path / "a.wav")
    seen, sent = _send(src, monkeypatch)
    info, data, size = sent[0]
    assert (info.format, info.samplerate, info.channels, info.subtype) == (
        "FLAC", 16000, 1, "PCM_16")
    assert info.frames == 32000  # 2,0 s
    assert size < src.stat().st_size / 5
    # Ääni alkaa yhä 1,000 sekunnin kohdalla (alle millisekunnin heitto).
    onset = int(np.argmax(np.abs(data) > 0.05))
    assert abs(onset / 16000 - 1.0) < 0.001
    # Kahden yhtä kovan kanavan keskiarvo: taso säilyy, ei leikkaannu.
    assert 0.45 < float(np.max(np.abs(data))) < 0.55
    unpack = seen[-1][4]
    assert "ffmpeg" in unpack and "pcm_s16le" in unpack
    assert seen[0][-1] == "/content/cache/k-16k/data.wav.flac"


def test_a_loud_file_is_clipped_not_wrapped(tmp_path, monkeypatch):
    src = tmp_path / "loud.wav"
    sf.write(src, np.full((48000, 1), 1.5, dtype="float32"), 48000, subtype="FLOAT")
    _seen, sent = _send(src, monkeypatch)
    data = sent[0][1]
    assert float(np.min(data[100:-100])) > 0.9


def test_the_transfer_says_it_was_packed(tmp_path, monkeypatch, capsys):
    events.enable(True)
    src = _click_wav(tmp_path / "Take.wav", seconds=30.0)
    monkeypatch.setattr(driver, "CHUNK_BYTES", 1000)
    monkeypatch.setattr(driver, "_execute_single", lambda *a, **k: 0)
    plan = [["speech-upload", "s", str(src), "/content/cache/k-16k/data.wav"]]
    assert driver.run(plan, lambda _: None, trail=events.StageTrail()) == 0
    lines = [json.loads(line.removeprefix("@@kuulas "))
             for line in capsys.readouterr().out.splitlines()
             if line.startswith("@@kuulas ")]
    stages = [e for e in lines if e["event"] == "stage" and e["stage"] == "upload"]
    assert stages and stages[0]["name"] == "Take.wav"
    got = [e for e in lines if e["event"] == "transfer"]
    assert len(got) >= 2
    assert all(e["packed"] == "flac" and e["original"] == src.stat().st_size for e in got)
    assert got[-1]["done"] == got[-1]["total"] < src.stat().st_size / 5


@pytest.mark.parametrize("rate", [44100, 16000, 8000])
def test_other_rates_keep_the_length(tmp_path, monkeypatch, rate):
    src = _click_wav(tmp_path / "a.wav", rate=rate, channels=1)
    _seen, sent = _send(src, monkeypatch)
    info = sent[0][0]
    assert info.samplerate == 16000 and abs(info.frames - 32000) <= 1
