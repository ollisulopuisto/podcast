"""Kohdistuksen mittari: vertailu ja kello ilman neuroverkkoa, Macia tai MLX:ää."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def bench(monkeypatch):
    # wordalign ei ole juuren ympäristössä: sama yksi tiedosto kuin Colabissa.
    align = _load("wordalign", ROOT / "packages/wordalign/src/wordalign.py")
    monkeypatch.setitem(__import__("sys").modules, "wordalign", align)
    return _load("align_bench", ROOT / "scripts/ab/align_bench.py")


def row(word, start, end):
    return {"word": word, "start": 1.0, "end": 1.2, "ctc_start": start, "ctc_end": end}


def test_the_same_times_are_the_same(bench):
    rows = [row("a", 1.0, 1.1), row("b", None, None)]
    assert bench.compare(rows, rows) == {
        "compared": 1, "same": 1, "over_a_frame": 0, "max_ms": 0.0, "acceptance_changed": 0,
    }


def test_one_frame_is_not_over_a_frame_and_two_are(bench):
    reference = [row("a", 1.00, 1.10), row("b", 2.00, 2.10)]
    found = bench.compare(reference, [row("a", 1.02, 1.10), row("b", 2.00, 2.14)])
    assert (found["same"], found["over_a_frame"]) == (0, 1)
    assert found["max_ms"] == pytest.approx(40)


def test_a_word_only_one_backend_accepts_is_counted_not_compared(bench):
    found = bench.compare([row("a", 1.0, 1.1)], [row("a", None, None)])
    assert (found["compared"], found["acceptance_changed"]) == (0, 1)


def test_different_words_are_not_compared(bench):
    with pytest.raises(ValueError, match="eri sanat"):
        bench.compare([row("a", 1.0, 1.1)], [row("b", 1.0, 1.1)])


def test_both_transcript_shapes_are_read(bench):
    words = [{"w": "a", "s": 1.0, "e": 1.2}, {"w": "b", "s": 5.0, "e": 9.0}]
    raw = bench.until(bench.raw_of({"words": words}), 6.0)
    kept = [w for s in raw["segments"] for w in s["words"]]
    assert kept == [{"word": "a", "start": 1.0, "end": 1.2}]
    whisper = {"segments": [{"words": [{"word": "a", "start": 1.0, "end": 1.2}]}]}
    assert bench.raw_of(whisper) is whisper


def test_a_missing_backend_is_said_and_a_failing_one_is_not_a_result(
    bench, monkeypatch, tmp_path, capsys
):
    transcript = tmp_path / "t.json"
    transcript.write_text(json.dumps({"words": [{"word": "a", "start": 1.0, "end": 1.2}]}))
    monkeypatch.setattr(
        bench.wordalign, "decode", lambda path: np.zeros(48000, dtype=np.float32)
    )

    def factory(name):
        if name == "mps":
            raise bench.wordalign.AlignerUnavailable("Kohdistimen laitetta ei ole: mps")
        if name == "mlx":
            return lambda chunk, words: 1 / 0
        return lambda chunk, words: [(0.5, 0.6)]

    assert bench.main(["x.wav", str(transcript)], factory=factory) == 0
    out, err = capsys.readouterr()
    assert "[mps] ei käytettävissä" in err
    assert "division by zero" in err
    assert "\nmps" not in out
    mlx = next(line for line in out.splitlines() if line.startswith("mlx"))
    assert "0/0" in mlx and mlx.split()[-1] == "1"
