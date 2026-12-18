"""Sparklen julkinen avain (base64) stdinissä annetusta yksityisestä avaimesta.

Julkaisu lukee yksityisen avaimen salaisuudesta ``SPARKLE_ED_PRIVATE_KEY`` ja
kirjoittaa julkisen puolen ``Info.plist``iin (``SUPublicEDKey``): avain joka
allekirjoittaa päivityksen ja avain jota sovellus vertaa eivät voi erkaantua,
eikä repoon commitoida mitään (sama malli kuin kuulasissa). Hyväksyy muodot,
joita Sparklen ``generate_keys -x`` on kirjoittanut: 32 tavun siemen,
libsodiumin 64 tavua (siemen + julkinen) ja vanha 96 tavun vienti. Ei tulosta
yksityisestä avaimesta mitään. Puhdasta Pythonia (RFC 8032, kuulasin
``scripts/sparkle_public_key.py``), joten ajuri ei tarvitse paketteja.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import sys

_P = 2**255 - 19
_D = -121665 * pow(121666, _P - 2, _P) % _P
_BY = 4 * pow(5, _P - 2, _P) % _P


def _recover_x(y: int) -> int:
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P:
        x = x * pow(2, (_P - 1) // 4, _P) % _P
    return _P - x if x % 2 else x


_B = (_recover_x(_BY), _BY, 1, _recover_x(_BY) * _BY % _P)


def _add(a: tuple, b: tuple) -> tuple:
    """Laajennetut twisted Edwards -koordinaatit (RFC 8032, 5.1.4)."""
    x1, y1, z1, t1 = a
    x2, y2, z2, t2 = b
    aa = (y1 - x1) * (y2 - x2) % _P
    bb = (y1 + x1) * (y2 + x2) % _P
    cc = 2 * t1 * t2 * _D % _P
    dd = 2 * z1 * z2 % _P
    e, f, g, h = bb - aa, dd - cc, dd + cc, bb + aa
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _mul(s: int, point: tuple) -> tuple:
    result = (0, 1, 1, 0)
    while s:
        if s & 1:
            result = _add(result, point)
        point = _add(point, point)
        s >>= 1
    return result


def _from_seed(seed: bytes) -> bytes:
    h = hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    x, y, z, _ = _mul(a, _B)
    zi = pow(z, _P - 2, _P)
    x, y = x * zi % _P, y * zi % _P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def public_key(private_b64: str) -> str:
    try:
        raw = base64.b64decode(private_b64.strip(), validate=True)
    except (binascii.Error, ValueError):
        raw = b""
    if len(raw) == 32:
        public = _from_seed(raw)
    elif len(raw) in (64, 96):
        public = raw[-32:]
    else:
        raise SystemExit("Ei Sparklen yksityinen avain (base64, 32, 64 tai 96 tavua).")
    return base64.b64encode(public).decode()


if __name__ == "__main__":
    print(public_key(sys.stdin.read()))
