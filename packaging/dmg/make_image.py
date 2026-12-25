"""A finished .app into the disk image people download. macOS system tools only.

The app is copied with ``ditto``, not ``shutil``: PyInstaller signs the bundle
last, and the signature covers extended attributes and symlinks. An ordinary
copy breaks it, and Gatekeeper refuses the app on someone else's Mac only.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _run(command: list[str]) -> None:
    """Fails with what the tool said: a step that failed silently would show
    up as a broken image."""
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"{' '.join(command)}\n{done.stderr.strip() or done.stdout.strip()}")


def make_image(app: Path, target: Path, *, volume: str, icons: tuple[Path, ...], background: Path) -> int:
    """``target`` holds the app, a link to Applications and the welcome window."""
    if sys.platform != "darwin":
        print("Levykuva on macOS:n muoto; muualla ei ole mitä tehdä.", file=sys.stderr)
        return 1
    if not app.is_dir():
        print(f"Virhe: {app} puuttuu. Aja ensin scripts/build_app.py.", file=sys.stderr)
        return 1
    target.parent.mkdir(parents=True, exist_ok=True)

    # The temporary folder is the image: what is put here is what people see.
    with tempfile.TemporaryDirectory(prefix="podcast-dmg-") as folder:
        staging = Path(folder)
        print(f"Kopioidaan {app.name}…")
        _run(["ditto", str(app), str(staging / app.name)])
        os.symlink("/Applications", staging / "Applications")
        icon = next((path for path in icons if path.exists()), None)
        if icon:
            shutil.copy2(icon, staging / ".VolumeIcon.icns")
            if shutil.which("SetFile"):
                _run(["SetFile", "-a", "C", str(staging)])

        target.unlink(missing_ok=True)
        print(f"Pakataan {target.name}…")
        # Uncompressed: restyle.py unpacks it at once and compresses the final one.
        _run(["hdiutil", "create", "-srcfolder", str(staging), "-volname", volume,
              "-fs", "HFS+", "-format", "UDRO", "-quiet", str(target)])

    _run([sys.executable, str(HERE / "restyle.py"), str(target), app.name, str(background)])
    print(f"\nValmis! Levykuva:\n  {target}  ({target.stat().st_size / 1e6:.0f} MB)")
    return 0
