"""Sparklen julkinen avain (base64) stdinissä annetusta yksityisestä avaimesta.

Julkaisu lukee yksityisen avaimen salaisuudesta ``SPARKLE_ED_PRIVATE_KEY`` ja
kirjoittaa julkisen puolen ``Info.plist``iin (``SUPublicEDKey``): avain joka
allekirjoittaa päivityksen ja avain jota sovellus vertaa eivät voi erkaantua,
eikä repoon commitoida mitään (sama malli kuin kuulasissa). Hyväksyy muodot,
joita Sparklen ``generate_keys -x`` on kirjoittanut: 32 tavun siemen,
libsodiumin 64 tavua (siemen + julkinen) ja vanha 96 tavun vienti. Ei tulosta
yksityisestä avaimesta mitään.
"""

from __future__ import annotations

import base64
import binascii
import sys


def public_key(private_b64: str) -> str:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    try:
        raw = base64.b64decode(private_b64.strip(), validate=True)
    except (binascii.Error, ValueError):
        raw = b""
    if len(raw) == 32:
        public = Ed25519PrivateKey.from_private_bytes(raw).public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    elif len(raw) in (64, 96):
        public = raw[-32:]
    else:
        raise SystemExit("Ei Sparklen yksityinen avain (base64, 32, 64 tai 96 tavua).")
    return base64.b64encode(public).decode()


if __name__ == "__main__":
    print(public_key(sys.stdin.read()))
