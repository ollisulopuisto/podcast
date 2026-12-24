"""Työnkulut ajavat vain naulattua koodia.

Tagi on siirrettävissä: ``actions/checkout@v7`` on se mihin sen omistaja, tai
tilin kaapannut, sen kulloinkin osoittaa. Julkaisukäännöksissä on
allekirjoitusavaimet, joten siellä vaihtunut toiminto saisi ne.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
RELEASES = [path for path in WORKFLOWS if re.search(r"^    tags:", path.read_text(encoding="utf-8"), re.M)]
USES = re.compile(r"^\s*(?:- )?uses:\s*(\S.*)$", re.MULTILINE)


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_every_action_is_an_exact_commit_with_its_version_beside_it(path):
    used = USES.findall(path.read_text(encoding="utf-8"))
    loose = [u for u in used if not u.startswith("./")
             and not re.search(r"@[0-9a-f]{40} # v\d+\.\d+\.\d+$", u)]
    assert loose == []


def test_the_release_workflows_are_found():
    assert {"build-autoraffkat.yml", "build-cli.yml", "build-podcast-magic.yml",
            "build-viewer.yml"} <= {path.name for path in RELEASES}


@pytest.mark.parametrize("path", RELEASES, ids=lambda p: p.name)
def test_a_release_is_not_built_from_a_shared_cache(path):
    """uv ei tarkista välimuistinsa sisältöä uudestaan lukkoa vasten."""
    text = path.read_text(encoding="utf-8")
    caches = re.findall(r"enable-cache: (.*)", text)
    assert all(value in ("false", "${{ github.ref_type != 'tag' }}") for value in caches)
    assert text.count("setup-uv@") == len(caches)
    assert text.count("setup-node@") == text.count("package-manager-cache: false")
