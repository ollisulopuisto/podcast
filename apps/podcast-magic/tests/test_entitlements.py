"""The signed app may run what numba compiles. It could not: the build named no
entitlements, and the hardened runtime ends the program at the first word time."""

from __future__ import annotations

import plistlib
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
JIT = {
    "com.apple.security.cs.allow-jit": True,
    "com.apple.security.cs.allow-unsigned-executable-memory": True,
}


def test_the_app_may_run_compiled_code_and_nothing_else_is_loosened():
    assert plistlib.loads((APP / "podcast-magic.entitlements").read_bytes()) == JIT


def test_both_signing_steps_use_the_entitlements():
    spec = (APP / "podcast-magic.spec").read_text(encoding="utf-8")
    assert spec.count("entitlements_file=ENTITLEMENTS") == 2
    assert "entitlements_file=None" not in spec


def test_the_release_checks_the_signed_app():
    workflow = (APP.parents[1] / ".github/workflows/build-podcast-magic.yml").read_text(encoding="utf-8")
    check = workflow.split("Signed app carries the JIT entitlements")[1].split("- name:")[0]
    assert all(name.rsplit(".", 1)[1] in check for name in JIT)
