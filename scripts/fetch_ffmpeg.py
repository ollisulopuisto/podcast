#!/usr/bin/env python3
"""The ffmpeg and ffprobe that go inside the packaged apps.

One source for every system, one pinned version, one place for the checksums.
Both apps' ``scripts/fetch_binaries.py`` call this, and automixer uses
autoraffkat's.

The builds are jellyfin-ffmpeg's portable ones: a maintained release line, plain
GPL (version 3), static, and built for macOS 12. The ones before them were
ffmpeg-static's b6.1.1, whose Mac files said ffmpeg 6.0 from 2023 and were built
with ``--enable-nonfree``, which may not be passed on. shaka-project's 8.1.2 was
tried and left: its Mac build is made for macOS 26.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import platform
import tarfile
import urllib.request
import zipfile
from pathlib import Path
from typing import NamedTuple

RELEASE = "8.1.3-2"
BASE = f"https://github.com/jellyfin/jellyfin-ffmpeg/releases/download/v{RELEASE}"
SOURCE = f"https://github.com/jellyfin/jellyfin-ffmpeg/tree/v{RELEASE}"
TOOLS = ("ffmpeg", "ffprobe")


class Build(NamedTuple):
    archive: str
    sha256: str
    #: Checksums of the unpacked tools. Without them a tool already on disk is
    #: never trusted, and the archive is fetched every time.
    tools: dict[str, str]


BUILDS = {
    ("darwin", "arm64"): Build(
        f"jellyfin-ffmpeg_{RELEASE}_portable_macarm64-gpl.tar.xz",
        "d898cc819e7c4e9219d6410ddbdaada0838f14bec6ff89e283639915394cb43f",
        {"ffmpeg": "e953803964c1281b3821aedca2fb0e486c61aef107f950d3ffc24f632d994677",
         "ffprobe": "521743b80d71cbbac90ffe18ce356430478d0dc1393c7cd6e92f35457b51bb92"},
    ),
    ("darwin", "x86_64"): Build(
        f"jellyfin-ffmpeg_{RELEASE}_portable_mac64-gpl.tar.xz",
        "d394180f1155f84857544a48a99869f5741ccc50c5a1f73d2797429a2b326448",
        {},
    ),
    ("linux", "x86_64"): Build(
        f"jellyfin-ffmpeg_{RELEASE}_portable_linux64-gpl.tar.xz",
        "1df84d04c4322902dba81c290508cdf3d89524d210b9fe03154bea6c4e3bfbb6",
        {"ffmpeg": "c03a86655431dd0bc2412f0c98c9712445b63c17daee3a9a6e4008c962a56ad1",
         "ffprobe": "72733c695f2445f61f79a7b6b68a02a05523c032f28f63649cdfdb2df8cb0622"},
    ),
    ("linux", "arm64"): Build(
        f"jellyfin-ffmpeg_{RELEASE}_portable_linuxarm64-gpl.tar.xz",
        "6522585818059cc886363fb1dee86ac9b8579fec3b914337fb92974ef9eb9884",
        {},
    ),
    ("windows", "x86_64"): Build(
        f"jellyfin-ffmpeg_{RELEASE}_portable_win64-clang-gpl.zip",
        "b65dd5011a80b5abec08bd559489cf188217238c8e38b5bf553504c974f5694d",
        {"ffmpeg": "90a67fc4bf07bbf4a996d890bd94ba09f38550abacb3b425c3bb0b7ba9933421",
         "ffprobe": "4af976137fae454a33c67f32b297621ed921f4ae418754e14bf6c53b5e99105c"},
    ),
}

NOTICE = f"""ffmpeg and ffprobe {RELEASE} (jellyfin-ffmpeg, portable build).

They are separate programs that this app starts. They are free software under
the GNU General Public License, version 3:
https://www.gnu.org/licenses/gpl-3.0.html

Source code: {SOURCE}
"""


def os_name(raw: str | None = None) -> str:
    """``platform.system()`` and its many spellings as one name."""
    name = (raw or platform.system()).lower()
    if "darwin" in name or "mac" in name:
        return "darwin"
    return "windows" if "win" in name else "linux"


def arch_name(raw: str | None = None) -> str:
    machine = (raw or platform.machine()).lower()
    return "arm64" if machine in ("aarch64", "arm64") else "x86_64"


def build_for(system: str, arch: str) -> Build:
    key = (os_name(system), arch_name(arch))
    if key not in BUILDS:
        raise SystemExit(f"No ffmpeg build for {'-'.join(key)}. "
                         f"There is one for: {', '.join('-'.join(k) for k in BUILDS)}")
    return BUILDS[key]


def download(url: str) -> bytes:
    print(f"Fetching {url}")
    with urllib.request.urlopen(url, timeout=120) as reply:
        return reply.read()


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _unpack(archive: str, data: bytes, member: str) -> bytes:
    """One named file from the archive; nothing else in it is written anywhere."""
    if archive.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as packed:
            return packed.read(member)
    with tarfile.open(fileobj=io.BytesIO(data)) as packed:
        content = packed.extractfile(member)
        if content is None:
            raise SystemExit(f"{member} in {archive} is not a file")
        return content.read()


def fetch(dest: Path, *, system: str | None = None, arch: str | None = None) -> Path:
    """Both tools and their licence notice in ``dest``."""
    system = os_name(system)
    # Windows on ARM runs the Intel build, and so does an app packed for Windows.
    build = build_for(system, arch or ("x86_64" if system == "windows" else arch_name()))
    suffix = ".exe" if system == "windows" else ""
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "FFMPEG.txt").write_text(NOTICE, encoding="utf-8")

    # The checksum and not the name: the folder can come from a cache, and an
    # old or changed tool would show only on the machine of whoever installs it.
    if build.tools and all(
        (dest / f"{tool}{suffix}").is_file()
        and _digest((dest / f"{tool}{suffix}").read_bytes()) == build.tools[tool]
        for tool in TOOLS
    ):
        print(f"ffmpeg {RELEASE} is already in {dest}")
        return dest

    data = download(f"{BASE}/{build.archive}")
    if _digest(data) != build.sha256:
        raise SystemExit(f"Wrong checksum: {build.archive}\n"
                         f"  expected {build.sha256}\n  got      {_digest(data)}")
    for tool in TOOLS:
        name = f"{tool}{suffix}"
        content = _unpack(build.archive, data, name)
        if build.tools and _digest(content) != build.tools[tool]:
            raise SystemExit(f"Wrong checksum: {name} in {build.archive}")
        target = dest / name
        target.unlink(missing_ok=True)
        target.write_bytes(content)
        target.chmod(0o755)
        print(f"Installed {target}")
    return dest


def main(default: Path) -> None:
    parser = argparse.ArgumentParser(description="Fetch the ffmpeg and ffprobe the app is packed with.")
    parser.add_argument("--os", choices=["darwin", "windows", "linux"], help="target system")
    parser.add_argument("--dest", type=Path, default=default, help="target folder (default: ./bin)")
    args = parser.parse_args()
    fetch(args.dest, system=args.os)
