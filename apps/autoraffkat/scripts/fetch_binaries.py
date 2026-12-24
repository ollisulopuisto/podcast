#!/usr/bin/env python3
"""Lataa staattiset ffmpeg- ja ffprobe-binäärit pakkausta varten.

Tukee macOS- ja Windows-alustoja.
"""

from __future__ import annotations

import argparse
import hashlib
import platform
import shutil
import tempfile
import urllib.request
from pathlib import Path

# macOS-binäärit tulevat `ffmpeg-static`-projektin julkaisuista. Sitä käyttää
# samanniminen npm-paketti, joten sitä ladataan päivittäin miljoonia kertoja —
# eli se on jotain muuta kuin yhden ihmisen kotisivu.
#
# Syy vaihtoon: evermeet.cx julkaisee vain x86_64-käännöksiä. Apple Siliconilla
# sellainen toimii vain Rosettan kautta, ja koko työkalun hitain vaihe on juuri
# ffmpeg. Rosettaa ei myöskään ole valmiiksi asennettuna, joten paketti pyysi
# ensimmäisellä ajolla asentamaan sen — tai jäi ilman verhokäyriä.
#
# Versio on naulattu ja tarkistussummat mukana. Käännösten pitää olla samat
# koneesta ja päivästä toiseen, eikä ulkopuolisen palvelimen vaihtama tiedosto
# saa päätyä pakettiin huomaamatta.
#
# Windows tulee samasta julkaisusta. Ennen se tuli gyan.dev'n
# `ffmpeg-release-essentials.zip`istä, joka vaihtuu eikä sille ollut summaa.
RELEASE = "b6.1.1"
BASE = f"https://github.com/eugeneware/ffmpeg-static/releases/download/{RELEASE}"
SHA256 = {
    "ffmpeg-darwin-arm64": "a90e3db6a3fd35f6074b013f948b1aa45b31c6375489d39e572bea3f18336584",
    "ffprobe-darwin-arm64": "bb2db6f5d8cef919da12fbf592119a987202a8c060a886f3cab091f9cab90b64",
    "ffmpeg-darwin-x64": "ebdddc936f61e14049a2d4b549a412b8a40deeff6540e58a9f2a2da9e6b18894",
    "ffprobe-darwin-x64": "fa3add0ce901f7241abe0dfc0155d958fc834aca3f8ce61f87cc712ae669c1e0",
    "ffmpeg-win32-x64": "04e1307997530f9cf2fe35cba2ca7e8875ca91da02f89d6c7243df819c94ad00",
    "ffprobe-win32-x64": "3a7e2dc003dc2cd1472827e4c7c4f056ae1ae0ae7c5bbc580c99b49827351ba4",
}


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _verify(path: Path, expected: str) -> None:
    """Tarkistussumma. Väärä tiedosto ei saa päätyä pakettiin hiljaa."""
    digest = _digest(path)
    if digest != expected:
        raise SystemExit(
            f"Tarkistussumma ei täsmää: {path.name}\n  odotettu {expected}\n  saatu    {digest}"
        )


def download_file(url: str, dest: Path) -> None:
    print(f"Ladataan: {url} -> {dest}")
    urllib.request.urlretrieve(url, str(dest))


def fetch_binaries(
    target_os: str | None = None, output_dir: Path | None = None
) -> Path:
    sys_name = (target_os or platform.system()).lower()
    machine = platform.machine().lower()
    if "darwin" in sys_name or "mac" in sys_name:
        slug = "darwin-arm64" if machine in ("aarch64", "arm64") else "darwin-x64"
        suffix = ""
    elif "win" in sys_name:
        slug, suffix = "win32-x64", ".exe"
    else:
        slug = suffix = ""

    dest_dir = output_dir or (Path(__file__).resolve().parents[1] / "bin")
    dest_dir.mkdir(parents=True, exist_ok=True)
    if not slug:
        return dest_dir

    print(f"Haetaan binäärit alustalle {slug} kohteeseen {dest_dir}...")
    with tempfile.TemporaryDirectory() as tmp:
        for tool in ("ffmpeg", "ffprobe"):
            asset = f"{tool}-{slug}"
            dest = dest_dir / f"{tool}{suffix}"
            # Summa eikä nimi: kansio voi tulla välimuistista, ja vanha tai
            # väärän arkkitehtuurin binääri hajoaisi vasta käyttäjän koneella.
            if dest.exists() and _digest(dest) == SHA256[asset]:
                print(f"{tool} on jo olemassa kohteessa {dest}")
                continue
            temp = Path(tmp) / asset
            download_file(f"{BASE}/{asset}", temp)
            _verify(temp, SHA256[asset])
            shutil.copy2(temp, dest)
            dest.chmod(0o755)
            print(f"Asennettu: {dest}")

    return dest_dir


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Hae staattiset ffmpeg- ja ffprobe-binäärit."
    )
    parser.add_argument(
        "--os", choices=["darwin", "windows", "linux"], help="Kohdekäyttöjärjestelmä"
    )
    parser.add_argument("--dest", type=Path, help="Kohdehakemisto (oletus: ./bin)")
    args = parser.parse_args()

    fetch_binaries(target_os=args.os, output_dir=args.dest)


if __name__ == "__main__":
    main()
