"""CI:n nopeutukset pysyvät sellaisina kuin ne päätettiin (2026-12-04).

Mac-ajurien jono oli 25–45 min, speechmixin ajasta 236/287 s meni yhteen
muistitestiin ja CodeQL:n Swift-ajo piti mac-ajuria noin 17 min kerrallaan.
Tarkistus on tekstiä, kuten ``test_workflow_permissions``issa.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def read(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def job(text: str, name: str) -> str:
    found = re.search(rf"^  {name}:\n(.*?)(?=^  [\w-]+:\n|\Z)", text, re.M | re.S)
    assert found, f"työ puuttuu: {name}"
    return found[1]


@pytest.mark.parametrize("workflow", ["tests.yml", "tests-linux.yml"])
def test_only_a_pull_request_leaves_the_long_tests_out(workflow):
    text = read(workflow)
    assert text.count('-m "not long"') == 1
    assert re.search(
        r'if \[ "\$EVENT_NAME" = pull_request \]; then\n[^\n]*-m "not long"\n'
        r"\s+else\n(?![^\n]*not long)[^\n]*--directory packages/speechmix pytest",
        text,
    ), "pitkät testit on ajettava aina muulloin kuin pull requestissa"


def test_the_ten_minute_memory_test_still_runs_on_pull_requests():
    source = (ROOT / "packages/speechmix/tests/test_streaming_master_long.py").read_text()
    assert re.search(
        r'\[10, pytest\.param\(30, marks=pytest\.mark\.long\),\s*'
        r"pytest\.param\(90, marks=pytest\.mark\.long\)\]",
        source,
    )


def test_autoraffkat_runs_in_parallel_on_macos():
    assert re.search(
        r"--directory apps/autoraffkat pytest -q -n auto", job(read("tests.yml"), "autoraffkat")
    )


def test_codeql_scans_swift_only_at_night_or_by_hand():
    text = read("codeql.yml")
    swift = job(text, "swift")
    assert "if: github.event_name == 'schedule' || github.event_name == 'workflow_dispatch'" in swift
    assert "runs-on: macos-latest" in swift
    assert re.search(r"schedule:\n\s+- cron:", text)


def test_codeql_still_scans_the_rest_on_every_change_without_a_mac():
    text = read("codeql.yml")
    rest = job(text, "analyze")
    assert "language: [actions, javascript-typescript, python]" in rest
    assert "runs-on: ubuntu-latest" in rest
    assert "if:" not in rest
    assert re.search(r"^  pull_request:", text, re.M) and re.search(r"^  push:", text, re.M)
