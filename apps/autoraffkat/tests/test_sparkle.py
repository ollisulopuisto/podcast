"""Sparkle-päivitykset: kehyksen haku ja upotus, käynnistys, appcast.

Sparkle 2 (``SPUStandardUpdaterController``) upotetaan PyInstallerin jälkeen
``Contents/Frameworks``iin ja allekirjoitetaan Sparklen ohjeen järjestyksessä.
Julkaisu allekirjoittaa notarisoidun DMG:n EdDSA-avaimella, ja appcastiin
kirjoitetaan vain allekirjoitus joka täsmää repossa olevaan julkiseen avaimeen.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import io
import sys
import tarfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from autoraffkat import updates

ROOT = Path(__file__).resolve().parents[1]


def _script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sparkle = _script("sparkle")
appcast = _script("sparkle_appcast")


# --- haku ---------------------------------------------------------------------


def _tarball():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz") as tar:
        def add(name, data=b"x", link=None):
            info = tarfile.TarInfo(name)
            if link:
                info.type, info.linkname = tarfile.SYMTYPE, link
            else:
                info.size = len(data)
            tar.addfile(info, None if link else io.BytesIO(data))
        add("./Sparkle.framework/Versions/B/Sparkle")
        add("./Sparkle.framework/Versions/Current", link="B")
        add("./Sparkle.framework/Sparkle", link="Versions/Current/Sparkle")
        add("./bin/sign_update")
        add("./Sparkle Test App.app/Contents/MacOS/x")
    return buf.getvalue()


def test_fetch_checks_the_pinned_checksum_and_keeps_the_symlinks(tmp_path, monkeypatch):
    data = _tarball()
    monkeypatch.setattr(sparkle, "SHA256", hashlib.sha256(data).hexdigest())
    fw = sparkle.fetch(tmp_path / "v", download=lambda url: data)
    assert fw == tmp_path / "v" / "Sparkle.framework"
    assert (fw / "Versions" / "Current").is_symlink()
    assert (fw / "Sparkle").is_symlink()
    assert (tmp_path / "v" / "bin" / "sign_update").is_file()
    assert not (tmp_path / "v" / "Sparkle Test App.app").exists()
    # toinen kutsu ei lataa uudestaan
    assert sparkle.fetch(tmp_path / "v", download=lambda url: pytest.fail("ladattiin")) == fw


def test_fetch_refuses_a_download_that_does_not_match(tmp_path):
    with pytest.raises(sparkle.SparkleError, match="sha256"):
        sparkle.fetch(tmp_path / "v", download=lambda url: b"not sparkle")
    assert not (tmp_path / "v" / "Sparkle.framework").exists()


def test_the_pin_is_an_official_release_url():
    assert sparkle.URL == (
        f"https://github.com/sparkle-project/Sparkle/releases/download/"
        f"{sparkle.VERSION}/Sparkle-{sparkle.VERSION}.tar.xz")
    assert len(sparkle.SHA256) == 64


# --- upotus ja allekirjoitus ---------------------------------------------------------


def test_embed_copies_with_ditto_signs_inside_out_and_reseals_the_app(tmp_path):
    app = tmp_path / "autoraffkat.app"
    (app / "Contents" / "MacOS").mkdir(parents=True)
    fw = tmp_path / "Sparkle.framework"
    fw.mkdir()
    ran = []
    sparkle.embed(app, fw, "Developer ID Application: X (T)", tmp_path / "e.plist",
                  run=lambda cmd, **_: ran.append(cmd))
    target = app / "Contents" / "Frameworks" / "Sparkle.framework"
    assert ran[0] == ["ditto", str(fw), str(target)]
    signed = [cmd[-1] for cmd in ran[1:]]
    b = f"{target}/Versions/B"
    assert signed == [f"{b}/XPCServices/Installer.xpc", f"{b}/XPCServices/Downloader.xpc",
                      f"{b}/Autoupdate", f"{b}/Updater.app", str(target), str(app)]
    for cmd in ran[1:]:
        assert cmd[:2] == ["codesign", "--force"]
        assert "--timestamp" in cmd and ["-o", "runtime"] == cmd[cmd.index("-o"):cmd.index("-o") + 2]
    assert "--preserve-metadata=entitlements" in ran[2]
    assert ran[-1][ran[-1].index("--entitlements") + 1] == str(tmp_path / "e.plist")


def test_embed_without_an_identity_signs_ad_hoc_without_a_timestamp(tmp_path):
    app = tmp_path / "a.app"
    ran = []
    sparkle.embed(app, tmp_path / "S.framework", None, tmp_path / "e.plist",
                  run=lambda cmd, **_: ran.append(cmd))
    for cmd in ran[1:]:
        assert cmd[cmd.index("--sign") + 1] == "-"
        assert "--timestamp" not in cmd


def test_the_spec_points_sparkle_at_the_feed_and_the_committed_key():
    spec = (ROOT / "autoraffkat.spec").read_text(encoding="utf-8")
    assert '"SUFeedURL": updates.FEED_URL' in spec or "SUFeedURL" in spec
    assert "SUPublicEDKey" in spec and "sparkle_public_ed_key.txt" in spec
    assert updates.FEED_URL == (
        "https://github.com/ollisulopuisto/podcast/releases/download/"
        "autoraffkat-updates/appcast.xml")


def test_the_committed_public_key_is_32_bytes_if_present():
    path = ROOT / "sparkle_public_ed_key.txt"
    if not path.exists():
        pytest.skip("julkinen avain ei vielä repossa")
    assert len(base64.b64decode(path.read_text().strip(), validate=True)) == 32


# --- käynnistys ---------------------------------------------------------------------


class _Fake:
    def __init__(self):
        self.calls = []


def _start(tmp_path, **kw):
    fake = _Fake()
    fw = tmp_path / "Sparkle.framework"
    fw.mkdir(exist_ok=True)
    args = {
        "platform": "darwin", "frozen": True, "framework": fw,
        "info": {"SUPublicEDKey": "a" * 44, "SUFeedURL": updates.FEED_URL},
        "load": lambda path: fake.calls.append(("load", path)),
        "make_controller": lambda: fake.calls.append(("controller",)) or "C",
        "add_menu_item": lambda controller: fake.calls.append(("menu", controller)),
        "main_thread": lambda fn: (fake.calls.append(("main",)), fn()),
    }
    args.update(kw)
    updates._controller = None
    return updates.start(**args), fake.calls


def test_start_loads_sparkle_on_the_main_thread_and_adds_the_menu_item(tmp_path):
    ok, calls = _start(tmp_path)
    assert ok
    assert calls == [("main",), ("load", tmp_path / "Sparkle.framework"),
                     ("controller",), ("menu", "C")]
    assert updates._controller == "C"


@pytest.mark.parametrize("change", [
    {"platform": "win32"}, {"frozen": False}, {"framework": None},
    {"info": {"SUFeedURL": updates.FEED_URL}},          # ei julkista avainta
])
def test_start_does_nothing_without_a_signed_mac_package(tmp_path, change):
    ok, calls = _start(tmp_path, **change)
    assert not ok and calls == []


def test_a_failing_sparkle_never_stops_the_app(tmp_path):
    def broken(path):
        raise RuntimeError("no bundle")
    ok, calls = _start(tmp_path, load=broken)
    assert not ok and ("controller",) not in calls


def test_the_framework_is_found_next_to_the_executable(tmp_path):
    exe = tmp_path / "autoraffkat.app" / "Contents" / "MacOS" / "autoraffkat"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    assert updates.framework_path(str(exe)) is None
    fw = tmp_path / "autoraffkat.app" / "Contents" / "Frameworks" / "Sparkle.framework"
    fw.mkdir(parents=True)
    assert updates.framework_path(str(exe)) == fw


def test_the_gui_starts_the_updater_after_the_window():
    gui = (ROOT / "src" / "autoraffkat" / "gui.py").read_text(encoding="utf-8")
    assert "updates.start()" in gui


# --- appcast --------------------------------------------------------------------------


def _keys():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key = Ed25519PrivateKey.generate()
    raw = key.public_key().public_bytes(serialization.Encoding.Raw,
                                        serialization.PublicFormat.Raw)
    return key, base64.b64encode(raw).decode()


def test_verify_accepts_only_a_signature_from_the_committed_key(tmp_path):
    dmg = tmp_path / "a.dmg"
    dmg.write_bytes(b"disk image")
    key, public = _keys()
    good = base64.b64encode(key.sign(b"disk image")).decode()
    assert appcast.verify(dmg, good, public)
    other, _ = _keys()
    bad = base64.b64encode(other.sign(b"disk image")).decode()
    assert not appcast.verify(dmg, bad, public)
    assert not appcast.verify(dmg, "not base64!", public)


CHANGELOG = """# Changelog

## [Unreleased]

## [2026.12.19.1] - 2026-12-19

### Fixed
- **Import: checkboxes** keep <their> size.
- Tuonti: valinnat.

## [2026.12.18.1] - 2026-12-18

### Fixed
- Old entry.
"""


def test_release_notes_are_this_versions_section_as_escaped_html():
    html = appcast.release_notes(CHANGELOG, "2026.12.19.1")
    assert "<h3>Fixed</h3>" in html
    assert "<li><strong>Import: checkboxes</strong> keep &lt;their&gt; size.</li>" in html
    assert "Old entry" not in html
    assert appcast.release_notes(CHANGELOG, "1.0") == ""


def test_the_appcast_has_one_signed_arm64_item(tmp_path):
    xml = appcast.render(
        version="2026.12.19.1",
        url="https://github.com/o/p/releases/download/autoraffkat-v2026.12.19.1/autoraffkat-arm64.dmg",
        length=1234, signature="c2ln", notes="<p>x</p>",
        pub_date="Sat, 19 Dec 2026 10:00:00 +0000")
    root = ET.fromstring(xml)
    ns = {"sparkle": "http://www.andymatuschak.org/xml-namespaces/sparkle"}
    items = root.findall("./channel/item")
    assert len(items) == 1
    item = items[0]
    assert item.find("sparkle:version", ns).text == "2026.12.19.1"
    assert item.find("sparkle:shortVersionString", ns).text == "2026.12.19.1"
    assert item.find("sparkle:hardwareRequirements", ns).text == "arm64"
    enc = item.find("enclosure")
    assert enc.get("length") == "1234"
    assert enc.get("{http://www.andymatuschak.org/xml-namespaces/sparkle}edSignature") == "c2ln"
    assert enc.get("type") == "application/octet-stream"
    assert item.find("description").text == "<p>x</p>"


def test_main_refuses_a_signature_that_does_not_match_the_key(tmp_path, capsys):
    dmg = tmp_path / "autoraffkat-arm64.dmg"
    dmg.write_bytes(b"disk image")
    key, public = _keys()
    (tmp_path / "pub.txt").write_text(public + "\n")
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG)
    other, _ = _keys()
    args = ["--version", "2026.12.19.1", "--dmg", str(dmg), "--url", "https://x/y.dmg",
            "--changelog", str(tmp_path / "CHANGELOG.md"),
            "--public-key-file", str(tmp_path / "pub.txt"), "--out", str(tmp_path / "appcast.xml")]
    bad = base64.b64encode(other.sign(b"disk image")).decode()
    assert appcast.main([*args, "--signature", bad]) == 1
    assert not (tmp_path / "appcast.xml").exists()
    assert "SUPublicEDKey" in capsys.readouterr().err
    good = base64.b64encode(key.sign(b"disk image")).decode()
    assert appcast.main([*args, "--signature", good]) == 0
    assert "2026.12.19.1" in (tmp_path / "appcast.xml").read_text()


def test_the_release_workflow_signs_after_stapling_and_publishes_the_feed():
    wf = (ROOT.parents[1] / ".github" / "workflows" / "build-autoraffkat.yml").read_text()
    staple = wf.index("Notarise and staple DMG")
    sign = wf.index("Sign the update for Sparkle")
    assert staple < sign
    assert "secrets.SPARKLE_ED_PRIVATE_KEY" in wf
    assert "--ed-key-file -" in wf
    assert "scripts/sparkle_appcast.py" in wf
    assert "autoraffkat-updates" in wf and "--clobber" in wf


def test_running_from_source_never_imports_appkit_for_updates(monkeypatch):
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    assert updates.start() is False
