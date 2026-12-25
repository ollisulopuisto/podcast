"""``--selftest-engines`` is what CI runs in the packaged app."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

from podcastmagic import selftest
from podcastmagic.__main__ import main


def test_one_broken_engine_fails_the_run_and_the_others_still_report(monkeypatch, capsys):
    def broken():
        raise ImportError("no module")

    monkeypatch.setattr(selftest, "checks", lambda: {"a": lambda: None, "b": broken, "c": lambda: None})
    assert main(["--selftest-engines"]) == 1
    said = capsys.readouterr()
    assert "a: ok" in said.out and "c: ok" in said.out
    assert "b: failed: ImportError: no module" in said.err


def test_only_a_mac_promises_the_mac_engines():
    assert set(selftest.checks("linux")) == set(selftest.checks("win32"))
    assert set(selftest.checks("darwin")) > set(selftest.checks("linux"))


@pytest.mark.skipif(sys.platform != "darwin", reason="mlx is Apple silicon only")
def test_every_engine_of_the_development_environment_passes(capsys):
    assert selftest.engines() == 0, capsys.readouterr().err


def test_the_packaged_app_answers_as_orukeets_worker(monkeypatch):
    """Orukeet starts ``sys.executable -u -m orukeet.worker``. In the package that
    is the app itself, which ended with «unrecognized arguments»."""
    ran = []
    worker = type(sys)("orukeet.worker")
    worker.main = lambda: ran.append("worker")
    monkeypatch.setitem(sys.modules, "orukeet", type(sys)("orukeet"))
    monkeypatch.setitem(sys.modules, "orukeet.worker", worker)
    assert main(["-u", "-m", "orukeet.worker"]) == 0
    assert ran == ["worker"]


@pytest.mark.skipif(sys.platform != "darwin", reason="orukeet is Apple silicon only")
def test_orukeet_still_starts_its_worker_that_way():
    process = importlib.import_module("orukeet.process")
    source = Path(process.__file__).read_text(encoding="utf-8")
    assert "[python or sys.executable, '-u', '-m', 'orukeet.worker']" in source
