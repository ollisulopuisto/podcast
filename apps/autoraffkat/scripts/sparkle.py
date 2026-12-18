"""Sparkle-kehys macOS-pakettiin: haku kiinnitetyllä tarkisteella ja upotus.

Sparkle tulee sen omasta GitHub-julkaisusta, ei kolmannen osapuolen
Python-paketista: päivittäjä asentaa koodia käyttäjän koneelle, joten sen
alkuperä on tarkistettava. Versio ja tarkiste kiinnitetään tähän; uusi versio
on oma muutoksensa.

Upotus tehdään PyInstallerin jälkeen, koska kehyksessä on symbolisia linkkejä
(``Versions/Current``), jotka ``ditto`` säilyttää. Allekirjoitus Sparklen
ohjeen järjestyksessä sisältä ulospäin (XPC-palvelut, Autoupdate, Updater.app,
kehys), ja lopuksi sovellus suljetaan uudelleen samalla identiteetillä ja
oikeuksilla, koska sen sisältö muuttui.
"""

from __future__ import annotations

import hashlib
import io
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
from pathlib import Path

#: Uusin julkaisu joka on ollut ulkona yli kuukauden (2.11.0 oli kolme päivää
#: vanha 2026-12-16). Tarkiste on GitHubin julkaisulle ilmoittama.
VERSION = "2.10.1"
SHA256 = "1a856d2a9edb8e628de88121d7be04cf0e2167f8641650b78fca00b14244cf27"
URL = (f"https://github.com/sparkle-project/Sparkle/releases/download/"
       f"{VERSION}/Sparkle-{VERSION}.tar.xz")

#: Paketista otetaan vain nämä: kehys sovellukseen ja allekirjoitustyökalu CI:lle.
KEEP = ("Sparkle.framework", "bin/sign_update")


class SparkleError(RuntimeError):
    pass


def _download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def fetch(dest: Path, download=_download) -> Path:
    """``dest/Sparkle.framework`` (ja ``dest/bin/sign_update``); ladataan kerran."""
    dest = Path(dest)
    stamp = dest / "VERSION"
    framework = dest / "Sparkle.framework"
    if framework.is_dir() and stamp.is_file() and stamp.read_text().strip() == VERSION:
        return framework
    data = download(URL)
    digest = hashlib.sha256(data).hexdigest()
    if digest != SHA256:
        raise SparkleError(f"Sparkle {VERSION}: sha256 {digest} ei ole kiinnitetty {SHA256}.")
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as tar:
            members = [m for m in tar.getmembers()
                       if any(m.name.lstrip("./").startswith(k) for k in KEEP)]
            tar.extractall(tmp, members=members, filter="data")
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        for keep in KEEP:
            source = Path(tmp) / keep
            target = dest / keep
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, target, symlinks=True)
            else:
                shutil.copy2(source, target)
    stamp.write_text(VERSION + "\n")
    return framework


def _sign(path: Path | str, identity: str | None, *extra: str) -> list[str]:
    cmd = ["codesign", "--force", "--sign", identity or "-", "-o", "runtime"]
    cmd += ["--timestamp"] if identity else ["--timestamp=none"]
    return [*cmd, *extra, str(path)]


def embed(app: Path, framework: Path, identity: str | None, entitlements: Path,
          run=subprocess.run) -> Path:
    """Kopioi kehyksen ``Contents/Frameworks``iin ja allekirjoittaa kaiken uudelleen.

    Ilman identiteettiä (paikallinen käännös) allekirjoitus on ad hoc.
    """
    target = Path(app) / "Contents" / "Frameworks" / "Sparkle.framework"
    if target.exists():
        shutil.rmtree(target)
    run(["ditto", str(framework), str(target)], check=True)
    b = target / "Versions" / "B"
    for cmd in (
        _sign(b / "XPCServices" / "Installer.xpc", identity),
        _sign(b / "XPCServices" / "Downloader.xpc", identity, "--preserve-metadata=entitlements"),
        _sign(b / "Autoupdate", identity),
        _sign(b / "Updater.app", identity),
        _sign(target, identity),
        _sign(app, identity, "--entitlements", str(entitlements)),
    ):
        run(cmd, check=True)
    return target
