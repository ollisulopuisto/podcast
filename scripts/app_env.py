"""PyInstaller in an environment that holds one app's own dependencies.

The development environment has every member's libraries, and PyInstaller packs
whatever an optional import can reach. scipy, fastapi and librosa try torch,
pandas and opentelemetry "if installed", so autoraffkat shipped PyTorch,
pyarrow and pandas: 1091 MB unpacked without ffmpeg, against 246 MB now.

A list of modules to leave out would need a new line for each new library in a
sibling, and nobody would notice the missing line. ``uv run --isolated`` builds
the environment from the lock file instead: what the app declares is what it
ships.
"""

from __future__ import annotations

import os
import shutil


def pyinstaller(package: str, *options: str) -> list[str]:
    """``uv run … python -m PyInstaller`` for one workspace member."""
    uv = os.environ.get("UV") or shutil.which("uv")
    if not uv:
        raise SystemExit("uv puuttuu: paketti käännetään sen tekemässä ympäristössä.")
    return [uv, "run", "--isolated", "--locked", "--package", package, *options,
            "python", "-m", "PyInstaller"]
