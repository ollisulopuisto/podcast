"""Sparklen appcast yhdelle julkaisulle: allekirjoitettu DMG ja sen muutokset.

Ajetaan julkaisussa notarisoinnin ja nitomisen jälkeen (nitominen muuttaa
DMG:n tavuja). Allekirjoitus tehdään Sparklen omalla ``sign_update``lla; tämä
tarkistaa sen vielä repossa olevaa julkista avainta vasten ennen kuin appcast
kirjoitetaan. Väärällä avaimella allekirjoitettu päivitys hylättäisiin
käyttäjän koneella hiljaa, ja kaikki jäisivät vanhaan versioon.

Appcastissa on vain uusin versio: Sparkle tarvitsee vain sen.
"""

from __future__ import annotations

import argparse
import base64
import email.utils
import html
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

SPARKLE_NS = "http://www.andymatuschak.org/xml-namespaces/sparkle"


def verify(path: Path, signature: str, public_key: str) -> bool:
    """Onko ``signature`` (base64) ``path``in Ed25519-allekirjoitus julkisella avaimella."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key, validate=True))
        key.verify(base64.b64decode(signature, validate=True), Path(path).read_bytes())
    except (InvalidSignature, ValueError):
        return False
    return True


def _inline(text: str) -> str:
    out = html.escape(text, quote=False)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)


def release_notes(changelog: str, version: str) -> str:
    """CHANGELOGin ``## [version]``-osio HTML:nä; tyhjä kun osiota ei ole."""
    lines = changelog.splitlines()
    head = f"## [{version}]"
    try:
        start = next(i for i, line in enumerate(lines) if line.startswith(head))
    except StopIteration:
        return ""
    out: list[str] = []
    in_list = False
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        if line.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_inline(line[2:].strip())}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if line.startswith("### "):
            out.append(f"<h3>{_inline(line[4:].strip())}</h3>")
        elif line.strip():
            out.append(f"<p>{_inline(line.strip())}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def render(*, version: str, url: str, length: int, signature: str, notes: str,
           pub_date: str) -> str:
    """Appcast, jossa yksi kohta. Vain Apple Silicon: DMG on arm64."""
    cdata = notes.replace("]]>", "]]]]><![CDATA[>")
    return "\n".join([
        '<?xml version="1.0" encoding="utf-8"?>',
        f'<rss version="2.0" xmlns:sparkle="{SPARKLE_NS}">',
        "  <channel>",
        "    <title>autoraffkat</title>",
        "    <item>",
        f"      <title>{escape(version)}</title>",
        f"      <pubDate>{escape(pub_date)}</pubDate>",
        f"      <sparkle:version>{escape(version)}</sparkle:version>",
        f"      <sparkle:shortVersionString>{escape(version)}</sparkle:shortVersionString>",
        "      <sparkle:hardwareRequirements>arm64</sparkle:hardwareRequirements>",
        f"      <description><![CDATA[{cdata}]]></description>",
        f"      <enclosure url={quoteattr(url)} length=\"{int(length)}\" "
        f"type=\"application/octet-stream\" sparkle:edSignature={quoteattr(signature)}/>",
        "    </item>",
        "  </channel>",
        "</rss>",
        "",
    ])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--version", required=True)
    parser.add_argument("--dmg", required=True, type=Path)
    parser.add_argument("--url", required=True)
    parser.add_argument("--signature", required=True)
    parser.add_argument("--public-key-file", required=True, type=Path)
    parser.add_argument("--changelog", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    public = args.public_key_file.read_text(encoding="utf-8").strip()
    signature = args.signature.strip()
    if not verify(args.dmg, signature, public):
        print("Allekirjoitus ei täsmää repon julkiseen avaimeen (SUPublicEDKey): "
              "SPARKLE_ED_PRIVATE_KEY on eri avainparista. Appcastia ei kirjoitettu.",
              file=sys.stderr)
        return 1
    notes = release_notes(args.changelog.read_text(encoding="utf-8"), args.version)
    args.out.write_text(render(
        version=args.version, url=args.url, length=args.dmg.stat().st_size,
        signature=signature, notes=notes,
        pub_date=email.utils.formatdate(usegmt=True),
    ), encoding="utf-8")
    print(f"Appcast: {args.out} ({args.version})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
