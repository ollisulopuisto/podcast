#!/usr/bin/env python3
"""Levykuva valmiista macOS-sovelluspaketista.

Ajetaan `build_app.py`:n jälkeen: se tekee `dist/Podcast Magic.app`, tämä pakkaa sen
jaettavaan muotoon. Työ on `packaging/dmg/make_image.py`:ssä, sama molemmille
sovelluksille; täällä on vain mikä sovellus on kyseessä.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
DMG_TOOLS = ROOT_DIR.parents[1] / "packaging" / "dmg"
APP_NAME = "Podcast Magic"


def make_dmg(app_path: Path | None = None, output: Path | None = None) -> int:
    sys.path.insert(0, str(DMG_TOOLS))
    from make_image import make_image

    return make_image(
        app_path or ROOT_DIR / "dist" / f"{APP_NAME}.app",
        output or ROOT_DIR / "dist" / f"{APP_NAME}.dmg",
        volume=APP_NAME,
        icons=(ROOT_DIR / "assets/podcast-magic.icns", ROOT_DIR / "assets/icon.icns"),
        background=DMG_TOOLS / "welcome-podcast-magic.png",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Pakkaa valmis sovelluspaketti levykuvaksi.")
    parser.add_argument("--app", type=Path, default=None,
                        help=f"sovelluspaketti (oletus dist/{APP_NAME}.app)")
    parser.add_argument("-o", "--output", type=Path, default=None,
                        help=f"kohdetiedosto (oletus dist/{APP_NAME}.dmg)")
    args = parser.parse_args()
    if shutil.which("hdiutil") is None:
        print("hdiutil puuttuu.", file=sys.stderr)
        raise SystemExit(1)
    try:
        raise SystemExit(make_dmg(app_path=args.app, output=args.output))
    except RuntimeError as exc:
        print(f"Levykuvan teko epäonnistui:\n{exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
