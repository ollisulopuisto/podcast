"""What starting the command imports, counted in a process of its own."""

import json
import subprocess
import sys

import fcp_subs_whisper.main as app

ENGINES = {"faster_whisper", "mlx_whisper", "torch", "pyannote"}


def test_the_command_starts_without_importing_the_engines():
    """All four were imported before ``--help`` or "File not found" could be printed."""
    code = (
        "import json, sys, fcp_subs_whisper.main;"
        "print(json.dumps(sorted({m.split('.')[0] for m in sys.modules})))"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          timeout=120, check=True)
    assert ENGINES & set(json.loads(done.stdout.splitlines()[-1])) == set()


def test_a_missing_engine_is_still_said_and_not_raised(monkeypatch, capsys):
    for name in ("mlx_whisper", "torch"):
        monkeypatch.setitem(sys.modules, name, None)
    assert app.transcribe_mlx("a.wav", "model") == []
    assert app.diarize("a.wav", "token") == []
    said = capsys.readouterr().out
    assert "mlx-whisper not installed" in said
    assert "pyannote.audio not installed" in said


def test_the_whisper_engines_are_called_as_before(monkeypatch):
    from types import SimpleNamespace as Fake

    piece = {"start": 1.0, "end": 2.0, "text": "Hei"}
    monkeypatch.setitem(sys.modules, "mlx_whisper", Fake(
        transcribe=lambda path, **kw: {"segments": [{**piece, "id": 0}]}))
    assert app.transcribe_mlx("a.wav", "model") == [piece]

    class Model:
        def __init__(self, name, device, compute_type):
            assert (name, device, compute_type) == ("small", "cpu", "int8")

        def transcribe(self, path, language, beam_size):
            return iter([Fake(**piece)]), Fake(duration=2.0)

    monkeypatch.setitem(sys.modules, "faster_whisper", Fake(WhisperModel=Model))
    assert app.transcribe_local("a.wav", "small", None, "auto") == [piece]
