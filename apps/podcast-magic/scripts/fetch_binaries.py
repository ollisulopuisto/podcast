#!/usr/bin/env python3
"""Pakettiin menevät ffmpeg ja ffprobe kansioon ``bin/``.

Lähde, versio ja tarkistussummat ovat ``scripts/fetch_ffmpeg.py``:ssä juuressa,
samat kaikille sovelluksille.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

APP = Path(__file__).resolve().parents[1]


def _shared():
    spec = importlib.util.spec_from_file_location(
        "fetch_ffmpeg", APP.parents[1] / "scripts" / "fetch_ffmpeg.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fetch_binaries() -> Path:
    return _shared().fetch(APP / "bin")


if __name__ == "__main__":
    _shared().main(APP / "bin")
