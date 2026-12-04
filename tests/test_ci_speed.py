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
def test_pull_requests_and_main_leave_the_long_tests_out(workflow):
    lines = [
        line for line in read(workflow).splitlines()
        if "--directory packages/speechmix pytest" in line
    ]
    assert lines and all('-m "not long"' in line for line in lines), lines


def test_the_long_tests_run_nightly_by_hand_and_for_releases():
    text = read("long-tests.yml")
    assert re.search(r"schedule:\n\s+- cron:", text)
    assert "workflow_call:" in text and "workflow_dispatch:" in text
    assert "runs-on: macos-latest" in text
    assert "--directory packages/speechmix pytest -q -m long" in text
    assert 'grep -q "skipped"' in text


@pytest.mark.parametrize(
    "workflow, builder",
    [
        ("build-autoraffkat.yml", "macos"),
        ("build-podcast-magic.yml", "build"),
        ("build-automixer-macos.yml", "release"),
    ],
)
def test_a_disk_image_is_not_built_before_the_long_tests_pass(workflow, builder):
    text = read(workflow)
    assert "uses: ./.github/workflows/long-tests.yml" in job(text, "long")
    built = job(text, builder)
    assert re.search(r"^    needs: \[?long\]?$", built, re.M)
    # Ei always()/!cancelled(): kaatunut pitkä ajo pysäyttää käännöksen.
    assert not re.search(r"^    if: .*(always\(\)|cancelled\(\))", built, re.M)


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
