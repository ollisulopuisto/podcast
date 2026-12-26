"""Käsiteltyjen puheraitojen välimuisti.

Ketju (liitännäinen, kuljettaja, normalisointi) on miksauksen kallein osa, ja
sama jakso viedään usein uudelleen vain siksi, että yksi raita, tasapaino tai
musiikki muuttui. Raidan ketjun tulos riippuu vain

* raidan omasta syötteestä (stemin sisältö lohkotasojen jälkeen),
* sen oman puhujan puhemaskista (kuljettaja nostaa vain omaa puhetta),
* ristivuodon poistossa myös muiden mikkien syötteistä,
* ketjun asetuksista, liitännäisestä ja sen asetuksista sekä koodista.

Avain on näiden tiiviste, joten yhden raidan muutos ajaa uudelleen vain sen
raidan. Kaikki ketjun jälkeinen (tasapainotus, pohjat, masteroitu raita,
ohjelmakatto, masterointi) ajetaan joka kerta, eikä se ole avaimessa.

Välimuisti ei saa koskaan kaataa miksausta: luku- tai kirjoitusvirhe tarkoittaa
vain, että raita käsitellään kuten ilman välimuistia.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import os
import shutil
import sys
import tempfile
from importlib import metadata

import numpy as np

from speechmix import earshot

#: Nosta kun tallennettu muoto tai avaimen sisältö muuttuu.
CACHE_VERSION = 1
#: Oletuskoko; ``AUTOMIXER_CACHE_MAX_GB`` muuttaa.
DEFAULT_MAX_GB = 20.0
_AUDIO = "audio.wav"
_META = "meta.json"
_TMP = ".tmp-"


def enabled(cache: bool | None) -> bool:
    """``cache`` jos se on annettu, muuten ``AUTOMIXER_CACHE`` (oletus päällä)."""
    if cache is not None:
        return bool(cache)
    return os.environ.get("AUTOMIXER_CACHE", "1").strip().lower() not in {"0", "no", "off", "false"}


def cache_dir() -> str:
    """``AUTOMIXER_CACHE_DIR``, Macissa ``~/Library/Caches``, muualla XDG."""
    override = os.environ.get("AUTOMIXER_CACHE_DIR", "").strip()
    if override:
        return override
    if sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Caches")
    else:
        base = os.environ.get("XDG_CACHE_HOME", "").strip() or os.path.join(
            os.path.expanduser("~"), ".cache"
        )
    return os.path.join(base, "automixer", "stems")


def max_bytes() -> int:
    try:
        gb = float(os.environ.get("AUTOMIXER_CACHE_MAX_GB", DEFAULT_MAX_GB))
    except ValueError:
        gb = DEFAULT_MAX_GB
    return int(max(gb, 0.0) * 1024**3)


def file_digest(path: str) -> str:
    """Tiedoston sisällön tiiviste (ei nimeä eikä aikaleimaa)."""
    digest = hashlib.blake2b(digest_size=20)
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def audio_digest(path: str) -> str:
    """Äänen tiiviste: WAVista vain ``fmt``- ja ``data``-lohkot.

    kuulas kirjoittaa jokaiseen stemiin ``bext``-lohkon, jossa on viennin
    päivämäärä ja kellonaika, joten sama ääni kahdesti vietynä eroaa tavuiltaan.
    Muut muodot (ja WAV jota ei osata lukea) tiivistetään kokonaan.
    """
    try:
        with open(path, "rb") as handle:
            head = handle.read(12)
            if len(head) < 12 or head[:4] not in (b"RIFF", b"RF64") or head[8:] != b"WAVE":
                return file_digest(path)
            digest = hashlib.blake2b(digest_size=20)
            seen = set()
            while True:
                header = handle.read(8)
                if len(header) < 8:
                    break
                name, size = header[:4], int.from_bytes(header[4:], "little")
                if name in (b"fmt ", b"data"):
                    seen.add(name)
                    digest.update(name)
                    left = None if (name == b"data" and size == 0xFFFFFFFF) else size
                    while left is None or left > 0:
                        block = handle.read(1 << 20 if left is None else min(left, 1 << 20))
                        if not block:
                            break
                        digest.update(block)
                        if left is not None:
                            left -= len(block)
                    if left is None:
                        break
                else:
                    handle.seek(size, os.SEEK_CUR)
                if size % 2:
                    handle.seek(1, os.SEEK_CUR)
            if seen != {b"fmt ", b"data"}:
                return file_digest(path)
            return digest.hexdigest()
    except OSError:
        return file_digest(path)


def mask_digest(mask) -> str | None:
    if mask is None:
        return None
    array = np.asarray(mask, dtype=bool)
    digest = hashlib.blake2b(digest_size=20)
    digest.update(str(array.shape).encode())
    digest.update(np.packbits(array).tobytes())
    return digest.hexdigest()


@functools.lru_cache(maxsize=1)
def code_digest() -> str:
    """Ketjun koodi: speechmixin lähteet ja ääniriippuvuuksien versiot.

    Kehityskäytössä speechmixin versio ei muutu joka muutoksella, joten
    lähdetiedostot ovat avaimessa. Paketoidussa sovelluksessa niitä ei välttämättä
    löydy tiedostoina; silloin versio riittää, koska se nousee julkaisussa.
    """
    import speechmix

    digest = hashlib.blake2b(digest_size=20)
    digest.update(str(CACHE_VERSION).encode())
    for name in ("speechmix", "automixer", "pedalboard", "numpy", "scipy"):
        try:
            digest.update(f"{name}={metadata.version(name)}".encode())
        except metadata.PackageNotFoundError:
            digest.update(f"{name}=?".encode())
    root = os.path.dirname(os.path.abspath(speechmix.__file__))
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(files):
            if name.endswith(".py"):
                path = os.path.join(folder, name)
                digest.update(os.path.relpath(path, root).encode())
                with contextlib.suppress(OSError):
                    digest.update(file_digest(path).encode())
    return digest.hexdigest()


def plugin_digest(path: str) -> str:
    """Liitännäisen tunniste: polku sekä paketin tiedostojen koot ja ajat.

    VST3 on kansio; sen sisältö muuttuu päivityksessä, polku ei.
    """
    if not path:
        return ""
    if path == earshot.SPEC:
        return hashlib.blake2b(earshot.identity().encode(), digest_size=20).hexdigest()
    digest = hashlib.blake2b(digest_size=20)
    digest.update(os.path.abspath(path).encode())
    try:
        if os.path.isdir(path):
            for folder, dirs, files in os.walk(path):
                dirs.sort()
                for name in sorted(files):
                    full = os.path.join(folder, name)
                    stat = os.stat(full)
                    digest.update(
                        f"{os.path.relpath(full, path)}:{stat.st_size}:{stat.st_mtime_ns}".encode()
                    )
        else:
            stat = os.stat(path)
            digest.update(f"{stat.st_size}:{stat.st_mtime_ns}".encode())
    except OSError:
        digest.update(b"missing")
    return digest.hexdigest()


def key(parts: dict) -> str:
    """Avain kuvauksesta, jossa on vain JSONiksi kelpaavia arvoja."""
    text = json.dumps(
        {"v": CACHE_VERSION, "code": code_digest(), **parts},
        sort_keys=True,
        default=repr,
    )
    return hashlib.blake2b(text.encode(), digest_size=24).hexdigest()


def has(entry: str) -> bool:
    """Onko raita tallessa (sisältöä ei vielä tarkisteta; ks. ``fetch``)."""
    folder = os.path.join(cache_dir(), entry)
    return os.path.isfile(os.path.join(folder, _META)) and os.path.isfile(
        os.path.join(folder, _AUDIO)
    )


def fetch(entry: str, target: str) -> dict | None:
    """Kopioi tallennetun raidan ``target``iin ja palauttaa sen tiedot, tai ``None``.

    Kopio eikä linkki: tasapainotus skaalaa työhakemiston tiedostoa paikallaan.
    """
    folder = os.path.join(cache_dir(), entry)
    meta_path = os.path.join(folder, _META)
    try:
        with open(meta_path, encoding="utf-8") as handle:
            meta = json.load(handle)
        if not isinstance(meta, dict) or not isinstance(meta.get("gain_db"), (int, float)):
            return None
        tmp = target + ".cache.wav"
        shutil.copyfile(os.path.join(folder, _AUDIO), tmp)
        os.replace(tmp, target)
        os.utime(meta_path)
    except (OSError, ValueError):
        return None
    return meta


def store(entry: str, source: str, meta: dict) -> bool:
    """Tallentaa käsitellyn raidan. Virhe ei pysäytä mitään; palauttaa onnistuiko."""
    root = cache_dir()
    final = os.path.join(root, entry)
    tmp = None
    try:
        os.makedirs(root, exist_ok=True)
        tmp = tempfile.mkdtemp(prefix=_TMP, dir=root)
        shutil.copyfile(source, os.path.join(tmp, _AUDIO))
        with open(os.path.join(tmp, _META), "w", encoding="utf-8") as handle:
            json.dump(meta, handle)
        if os.path.isdir(final):
            shutil.rmtree(final, ignore_errors=True)
        os.rename(tmp, final)
        tmp = None
        return True
    except OSError:
        return False
    finally:
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)


def prune(limit: int | None = None) -> int:
    """Poistaa vanhimmin käytetyt raidat, kunnes koko on enintään ``limit``.

    Palauttaa poistettujen määrän. Kesken olevia tallennuksia ei kosketa.
    """
    limit = max_bytes() if limit is None else limit
    root = cache_dir()
    try:
        names = os.listdir(root)
    except OSError:
        return 0
    entries = []
    for name in names:
        if name.startswith(_TMP):
            continue
        folder = os.path.join(root, name)
        try:
            size = sum(
                os.path.getsize(os.path.join(folder, f)) for f in os.listdir(folder)
            )
            used = os.path.getmtime(os.path.join(folder, _META))
        except OSError:
            used, size = 0.0, 0
        entries.append((used, size, folder))
    total = sum(size for _, size, _ in entries)
    removed = 0
    for _, size, folder in sorted(entries):
        if total <= limit:
            break
        shutil.rmtree(folder, ignore_errors=True)
        total -= size
        removed += 1
    return removed
