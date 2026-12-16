"""``--align-only``: valmiin sanatiedoston alut kohdistetaan ääneen erikseen.

kuulas saa ensin nopean litteroinnin (``--audio`` ilman ``--align``) ja pyytää
tarkat alut myöhemmin tällä. Sanat eivät muutu, vain ajat; jokainen sana
kantaa ``i``:n, sen paikan nopeassa tiedostossa, koska kohdistettu sana voi
siirtyä naapurinsa ohi ja järjestys muuttua (``docs/KUULAS-COLAB.md``).
"""

from __future__ import annotations

import json
import os
import sys

import pytest

from colabtranscribe import __main__ as cli
from colabtranscribe import driver
from colabtranscribe.colab import pipeline
from colabtranscribe.onboarding import OnboardingReport
from colabtranscribe.options import RunOptions, pipeline_args

FAST = {
    "version": 1,
    "timing": "whisper",
    "language": "en",
    "rejected": 0,
    "words": [{"w": "moi", "s": 1.0, "e": 1.3}, {"w": "hei", "s": 2.0, "e": 2.2}],
}


# --- Asetukset ---------------------------------------------------------------------


def test_align_only_sends_the_align_source_and_not_the_transcribe_flag():
    args = pipeline_args(RunOptions(source="audio", align_only=True))
    assert args[args.index("--source") + 1] == "align"
    assert "--align" not in args


def test_align_only_is_colab_only_and_does_not_mix_with_align():
    with pytest.raises(ValueError, match="align_only"):
        RunOptions(source="audio", align_only=True, backend="orukeet")
    with pytest.raises(ValueError, match="align_only"):
        RunOptions(source="audio", align_only=True, align=True)
    with pytest.raises(ValueError, match="align_only"):
        RunOptions(source="tracks", align_only=True)


# --- Colab-pää ---------------------------------------------------------------------


def _fixture(tmp_path, monkeypatch, shift=0.5, align_all=True, words=FAST):
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "puhe.wav").write_bytes(b"x")
    if words is not None:
        (tmp_path / "in" / "puhe.words.json").write_text(json.dumps(words), encoding="utf-8")
    order, seen = [], []
    monkeypatch.setattr(pipeline, "install_aligner", lambda: order.append("install"))
    monkeypatch.setattr(pipeline, "check_aligner", lambda: order.append("check"))

    def transcribe(*_a, **_k):
        raise AssertionError("align-only ei litteroi")

    def align_files(jobs):
        order.append("align")
        seen.extend(jobs)
        out = {}
        for job in jobs:
            rows = []
            for k, w in enumerate(job["raw"]["words"]):
                row = dict(w) | {"ctc_start": None, "ctc_end": None}
                if align_all and k == 0:
                    row |= {"ctc_start": w["start"] + shift, "ctc_end": w["end"] + shift}
                rows.append(row)
            out[job["name"]] = {"rows": rows, "rejected": []}
        return out

    monkeypatch.setattr(pipeline, "transcribe_file", transcribe)
    monkeypatch.setattr(pipeline, "align_files", align_files)
    return order, seen


def _result(tmp_path):
    return json.loads((tmp_path / "out" / "puhe.words.json").read_text(encoding="utf-8"))


def test_the_fast_words_are_aligned_and_marked_ctc_v1(tmp_path, monkeypatch):
    order, seen = _fixture(tmp_path, monkeypatch)
    pipeline.run_align(str(tmp_path / "in"), str(tmp_path / "out"))
    doc = _result(tmp_path)
    assert order == ["install", "check", "align"]
    assert seen[0]["raw"]["words"][0] == {"word": "moi", "start": 1.0, "end": 1.3}
    assert doc["timing"] == "ctc-v1"
    assert doc["language"] == "en"  # sama kuin nopeassa tiedostossa
    assert doc["rejected"] == 1
    assert doc["words"] == [
        {"w": "moi", "s": 1.5, "e": 1.8, "i": 0},
        {"w": "hei", "s": 2.0, "e": 2.2, "i": 1},
    ]


def test_a_word_that_moves_past_its_neighbour_keeps_its_id(tmp_path, monkeypatch):
    _fixture(tmp_path, monkeypatch, shift=1.5)
    pipeline.run_align(str(tmp_path / "in"), str(tmp_path / "out"))
    assert [(w["w"], w["i"]) for w in _result(tmp_path)["words"]] == [("hei", 1), ("moi", 0)]


def test_a_missing_words_file_is_an_error_before_the_aligner_loads(tmp_path, monkeypatch):
    order, _ = _fixture(tmp_path, monkeypatch, words=None)
    with pytest.raises(RuntimeError, match=r"puhe\.words\.json"):
        pipeline.run_align(str(tmp_path / "in"), str(tmp_path / "out"))
    assert order == []


def test_nothing_aligned_writes_no_file(tmp_path, monkeypatch):
    _fixture(tmp_path, monkeypatch, align_all=False)
    with pytest.raises(RuntimeError, match="yksikään"):
        pipeline.run_align(str(tmp_path / "in"), str(tmp_path / "out"))
    assert not (tmp_path / "out" / "puhe.words.json").exists()


def test_main_align_installs_no_speech_recognizer(monkeypatch):
    called, installed = [], []
    monkeypatch.setattr(sys, "argv", ["pipeline.py", "--source", "align"])
    monkeypatch.setattr(pipeline.os, "makedirs", lambda *a, **k: None)
    monkeypatch.setattr(pipeline, "install_dependencies", lambda *a, **k: installed.append("asr"))
    monkeypatch.setattr(pipeline, "install_ffmpeg", lambda: installed.append("ffmpeg"))
    monkeypatch.setattr(pipeline, "run_align", lambda *a, **k: called.append(a))
    pipeline.main()
    assert installed == ["ffmpeg"]
    assert called == [("/content/input", "/content/output")]


# --- Komentorivi -------------------------------------------------------------------


@pytest.fixture
def fast(tmp_path):
    audio = tmp_path / "Olli 1.wav"
    audio.write_bytes(b"aaa")
    out = tmp_path / "sanat"
    out.mkdir()
    (out / "Olli 1.words.json").write_text(json.dumps(FAST), encoding="utf-8")
    return audio, out


def _args(fast, *extra):
    audio, out = fast
    return ["--audio", str(audio), "--json", str(out), "--align-only", *extra]


def test_the_plan_uploads_the_words_and_the_aligner_and_runs_align(fast, capsys):
    assert cli.main(_args(fast, "--dry-run")) == 0
    out = capsys.readouterr().out.replace("'", "")
    assert "/content/input/Olli 1.words.json" in out
    assert "/content/wordalign.py" in out
    assert "--source align" in out
    assert "--source audio" not in out


def test_the_plan_reuses_the_uploaded_audio_cache(fast):
    options = RunOptions(source="audio", output_dir=str(fast[1]), align_only=True)
    plan = driver.plan_audio_commands(options, [str(fast[0])], reuse_session=True)
    assert ["cache-list", "whisper"] in plan


def test_align_only_needs_the_fast_words_file(fast, capsys):
    os.remove(fast[1] / "Olli 1.words.json")
    assert cli.main(_args(fast, "--dry-run")) == 1
    assert "Olli 1.words.json" in capsys.readouterr().err


def test_an_already_aligned_file_is_refused(fast, capsys):
    (fast[1] / "Olli 1.words.json").write_text(
        json.dumps(FAST | {"timing": "ctc-v1"}), encoding="utf-8"
    )
    assert cli.main(_args(fast, "--dry-run")) == 1
    assert "ctc-v1" in capsys.readouterr().err


def test_align_only_and_align_are_refused_together(fast, capsys):
    assert cli.main(_args(fast, "--align", "--dry-run")) == 1
    assert "--align-only" in capsys.readouterr().err


@pytest.fixture
def ready(monkeypatch):
    monkeypatch.setattr(cli, "check_environment", lambda: OnboardingReport(items=[]))


def _runner(doc):
    def fake_run(commands, log, timeout=None, on_progress=None, **_):
        for command in commands:
            if command[:2] == ["colab", "download"] and doc is not None:
                with open(os.path.join(command[5], "Olli 1.words.json"), "w") as f:
                    json.dump(doc, f)
        return 0

    return fake_run


def test_a_successful_run_replaces_the_fast_file(fast, ready, monkeypatch):
    aligned = FAST | {"timing": "ctc-v1"}
    monkeypatch.setattr(cli.driver, "run", _runner(aligned))
    assert cli.main(_args(fast)) == 0
    assert json.loads((fast[1] / "Olli 1.words.json").read_text())["timing"] == "ctc-v1"


def test_a_run_that_brings_nothing_keeps_the_fast_file_and_fails(fast, ready, monkeypatch, capsys):
    monkeypatch.setattr(cli.driver, "run", _runner(None))
    assert cli.main(_args(fast)) == 1
    assert json.loads((fast[1] / "Olli 1.words.json").read_text()) == FAST
    assert "Olli 1.words.json" in capsys.readouterr().err
