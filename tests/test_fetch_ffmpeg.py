"""Only the ffmpeg whose checksum is in this repository ends up in a package.

A wrong or swapped binary shows nowhere: the package builds, starts, and fails
on someone else's machine at the first sound.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("fetch_ffmpeg", ROOT / "scripts" / "fetch_ffmpeg.py")
ff = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ff)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _archive(name: str, files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    if name.endswith(".zip"):
        with zipfile.ZipFile(out, "w") as packed:
            for path, data in files.items():
                packed.writestr(path, data)
    else:
        with tarfile.open(fileobj=out, mode="w:xz") as packed:
            for path, data in files.items():
                info = tarfile.TarInfo(path)
                info.size = len(data)
                packed.addfile(info, io.BytesIO(data))
    return out.getvalue()


@pytest.fixture
def server(monkeypatch):
    """A release whose checksums match, with files that say what they are."""
    asked, serves, builds = [], {}, {}
    for (system, arch), real in ff.BUILDS.items():
        suffix = ".exe" if system == "windows" else ""
        tools = {tool: f"{tool} {system} {arch}".encode() for tool in ff.TOOLS}
        data = _archive(real.archive, {
            **{f"{tool}{suffix}": content for tool, content in tools.items()},
            "../outside": b"no",
        })
        serves[real.archive] = data
        builds[system, arch] = ff.Build(
            real.archive, _sha(data),
            {tool: _sha(content) for tool, content in tools.items()} if real.tools else {})

    def download(url):
        asked.append(url.rsplit("/", 1)[1])
        return serves[asked[-1]]

    monkeypatch.setattr(ff, "download", download)
    monkeypatch.setattr(ff, "BUILDS", builds)
    return asked, serves


@pytest.mark.parametrize(("system", "arch"), list(ff.BUILDS))
def test_both_tools_come_from_the_pinned_archive(server, tmp_path, system, arch):
    folder = tmp_path / "bin"
    ff.fetch(folder, system=system, arch=arch)
    suffix = ".exe" if system == "windows" else ""
    assert {path.name for path in folder.iterdir()} == {
        f"ffmpeg{suffix}", f"ffprobe{suffix}", "FFMPEG.txt"}
    assert (folder / f"ffprobe{suffix}").read_bytes() == f"ffprobe {system} {arch}".encode()
    assert [path.name for path in tmp_path.iterdir()] == ["bin"], "nothing outside the folder"


@pytest.mark.parametrize(("system", "arch"), list(ff.BUILDS))
def test_a_changed_archive_stops_the_build(server, tmp_path, system, arch):
    _, serves = server
    serves[ff.BUILDS[system, arch].archive] += b"changed"
    with pytest.raises(SystemExit, match="Wrong checksum"):
        ff.fetch(tmp_path, system=system, arch=arch)
    assert [path.name for path in tmp_path.iterdir()] == ["FFMPEG.txt"]


def test_a_tool_already_there_is_checked_too(server, tmp_path):
    """The build gets the folder from a cache, and a name proves nothing."""
    asked, _ = server
    ff.fetch(tmp_path, system="linux", arch="x86_64")
    ff.fetch(tmp_path, system="linux", arch="x86_64")
    assert len(asked) == 1, "a tool with the right checksum is not fetched again"
    (tmp_path / "ffmpeg").write_bytes(b"changed")
    ff.fetch(tmp_path, system="linux", arch="x86_64")
    assert len(asked) == 2
    assert (tmp_path / "ffmpeg").read_bytes() == b"ffmpeg linux x86_64"


def test_a_tool_without_a_checksum_of_its_own_is_never_trusted(server, tmp_path):
    asked, _ = server
    for _ in range(2):
        ff.fetch(tmp_path, system="darwin", arch="x86_64")
    assert len(asked) == 2


def test_windows_gets_the_intel_build_whatever_the_machine(server, tmp_path, monkeypatch):
    monkeypatch.setattr(ff.platform, "machine", lambda: "arm64")
    ff.fetch(tmp_path, system="windows")
    assert (tmp_path / "ffmpeg.exe").read_bytes() == b"ffmpeg windows x86_64"


def test_the_systems_we_build_for_have_checksums_for_the_tools_too():
    for key in [("darwin", "arm64"), ("windows", "x86_64"), ("linux", "x86_64")]:
        assert set(ff.BUILDS[key].tools) == set(ff.TOOLS), key


def test_the_package_says_where_the_source_code_is(server, tmp_path):
    """The GPL asks for it wherever the program is passed on."""
    ff.fetch(tmp_path, system="linux", arch="x86_64")
    notice = (tmp_path / "FFMPEG.txt").read_text(encoding="utf-8")
    assert "GNU General Public License" in notice
    assert ff.SOURCE in notice


@pytest.mark.parametrize("app", ["autoraffkat", "podcast-magic"])
def test_the_apps_use_this_and_nothing_of_their_own(app):
    script = ROOT / "apps" / app / "scripts" / "fetch_binaries.py"
    assert "http" not in script.read_text(encoding="utf-8")
    done = subprocess.run([sys.executable, str(script), "--help"], capture_output=True, text=True)
    assert "--dest" in done.stdout, done.stderr
    build = (script.parent / "build_app.py").read_text(encoding="utf-8")
    assert "fetch_binaries()" in build
    assert "_ffmpeg = (" not in build, "a tool left from an older version must not stay"


@pytest.mark.parametrize("workflow", ["build-autoraffkat.yml", "build-podcast-magic.yml"])
def test_the_ci_cache_changes_with_the_version(workflow):
    text = (ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
    keys = [line for line in text.splitlines() if "key: ffmpeg-" in line]
    assert keys
    assert all("hashFiles('scripts/fetch_ffmpeg.py')" in line for line in keys), keys
