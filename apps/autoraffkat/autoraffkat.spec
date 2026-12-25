# -*- mode: python ; coding: utf-8 -*-
from __future__ import annotations

import os
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

block_cipher = None

BASE_DIR = Path(SPEC).parent.resolve()
SRC_DIR = BASE_DIR / "src"

# Kerran kukin: `paths.get_resource_path` lukee paketin juuresta. Kuvakkeesta
# vain se jota alusta käyttää (`paths.get_app_icon_path`): kaikki koot kahteen
# kertaan olivat 12 Mt.
datas = [(str(SRC_DIR / "autoraffkat" / "server" / "static"), "server/static")]
icon_file = {"darwin": "autoraffkat.icns", "win32": "autoraffkat.ico"}.get(
    sys.platform, "icon_512.png")
if (BASE_DIR / "assets" / icon_file).exists():
    datas.append((str(BASE_DIR / "assets" / icon_file), "assets"))

datas += collect_data_files("pedalboard")

binaries = []
bin_dir = BASE_DIR / "bin"
if bin_dir.exists():
    for f in bin_dir.glob("*"):
        if f.is_file() and not f.name.startswith("."):
            binaries.append((str(f), "bin"))

binaries += collect_dynamic_libs("pedalboard")

hiddenimports = [
    "autoraffkat",
    "autoraffkat.paths",
    "autoraffkat.gui",
    "autoraffkat.audio.binaries",
    "pedalboard",
    "pyloudnorm",
    "fastapi",
    "fastapi.staticfiles",
    "fastapi.responses",
    "uvicorn",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespans",
    "uvicorn.lifespans.auto",
    "webview",
]
if sys.platform == "darwin":
    hiddenimports += [
        "webview.platforms.cocoa",
        "objc",
        "AppKit",
        "WebKit",
        "Foundation",
        # Renderöinti AVFoundationilla (render_av.py). Tuodaan funktion
        # sisällä, joten PyInstaller ei näe niitä itse; ilman niitä
        # renderöinti putoaa ffmpegiin ja loki kertoo sen.
        "AVFoundation",
        "CoreMedia",
        "Quartz",
    ]
elif sys.platform.startswith("win"):
    hiddenimports += [
        "webview.platforms.winforms",
        "webview.platforms.edgechromium",
    ]

hiddenimports += collect_submodules("uvicorn")
hiddenimports += collect_submodules("autoraffkat")
# Jaettu kirjasto kokonaisuudessaan: lähdeajon ``-m``-lapsi ei näy
# tuontigraafissa, ja pakattu lapsi käynnistyy sisäisen komentotilan kautta.
# ``speechmix.editor`` on nyt yksi niistä.
hiddenimports += collect_submodules("speechmix")

a = Analysis(
    [str(SRC_DIR / "autoraffkat" / "__main__.py")],
    pathex=[str(SRC_DIR)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

darwin_icon = None
for _name in ("autoraffkat.icns", "icon.icns"):
    _p = BASE_DIR / "assets" / _name
    if _p.exists():
        darwin_icon = str(_p)
        break

win_icon = None
for _name in ("autoraffkat.ico", "icon.ico"):
    _p = BASE_DIR / "assets" / _name
    if _p.exists():
        win_icon = str(_p)
        break

icon_path = darwin_icon if sys.platform == "darwin" else win_icon

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="autoraffkat",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=os.environ.get("APPLE_SIGNING_IDENTITY"),
    entitlements_file=str(BASE_DIR / "autoraffkat.entitlements") if sys.platform == "darwin" else None,
    icon=icon_path,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="autoraffkat",
)

if sys.platform == "darwin":
    # Sama muoto kuin podcast-magicilla: oletus on `pyproject.toml`in versio ja
    # `tests/test_workspace_agrees.py` vahtii että ne pysyvät samana. macOS päättää
    # `CFBundleVersion`ista tarjoaako se päivitystä, joten jälkeen jäänyt luku
    # ei kaada mitään — se vain jättää päivityksen tarjoamatta.
    version = os.environ.get("AR_VERSION", "2026.12.24.1")
    bundle_icon_file = os.path.basename(darwin_icon) if darwin_icon else "autoraffkat.icns"
    # Sparkle (``autoraffkat.updates``, ``scripts/sparkle.py``): syöte ja
    # julkinen EdDSA-avain. Julkaisu laskee avaimen salaisuudesta
    # (``scripts/sparkle_public_key.py``) ennen käännöstä; ilman sitä
    # päivittäjä ei käynnisty lainkaan, jottei allekirjoittamatonta
    # päivitystä voi asentaa.
    sys.path.insert(0, str(SRC_DIR))
    from autoraffkat.updates import FEED_URL

    sparkle_keys = {"SUFeedURL": FEED_URL, "SUEnableAutomaticChecks": True}
    if os.environ.get("SPARKLE_PUBLIC_KEY", "").strip():
        sparkle_keys["SUPublicEDKey"] = os.environ.get("SPARKLE_PUBLIC_KEY").strip()
    app = BUNDLE(
        coll,
        name="autoraffkat.app",
        icon=darwin_icon,
        bundle_identifier="com.sulopuis.autoraffkat",
        codesign_identity=os.environ.get("APPLE_SIGNING_IDENTITY"),
        entitlements_file=str(BASE_DIR / "autoraffkat.entitlements"),
        info_plist={
            "CFBundleName": "autoraffkat",
            "CFBundleDisplayName": "autoraffkat",
            "CFBundleVersion": version,
            "CFBundleShortVersionString": version,
            # Sparklen ikkuna näkyy vain kielellä jonka sovellus ilmoittaa.
            "CFBundleLocalizations": ["fi", "en"],
            "CFBundleIconFile": bundle_icon_file,
            "NSHighResolutionCapable": "True",
            "NSRequiresAquaSystemAppearance": "False",
            **sparkle_keys,
            "CFBundleDocumentTypes": [
                {
                    "CFBundleTypeName": "Final Cut Pro XML",
                    "CFBundleTypeRole": "Editor",
                    "LSHandlerRank": "Alternate",
                    "LSItemContentTypes": [
                        "com.apple.finalcutpro.xml",
                        "public.xml",
                    ],
                    "CFBundleTypeExtensions": ["fcpxml", "fcpxmld", "xml"],
                }
            ],
        },
    )
