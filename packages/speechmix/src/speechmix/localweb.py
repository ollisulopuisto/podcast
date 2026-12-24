"""Kuka saa puhua sovelluksen paikalliselle palvelimelle.

Palvelin kuuntelee omaa konetta, mutta selain ajaa samalla koneella muidenkin
sivuja: mikä tahansa auki oleva sivusto voi lähettää pyynnön osoitteeseen
``127.0.0.1:8731``. Yksi tarkistus kaikille sovelluksille, ettei toinen jää
ilman — podcast-magicilta tämä puuttui kolme viikkoa autoraffkatin jälkeen.

Pelkkiä otsakkeita, ei verkkokehystä: paketti ei riipu FastAPIsta.
"""

from __future__ import annotations

import contextlib
import ipaddress
import socket
from collections.abc import Mapping
from urllib.parse import urlsplit

# Testit lisäävät tähän testiasiakkaan nimen; tuotannossa tyhjä.
EXTRA_HOSTS: set[str] = set()


def own_host(header: str, configured: str) -> bool:
    """Osoittaako pyynnön ``Host`` tänne tavalla jota vieras ei voi väärentää.

    Uudelleensidonta tarvitsee julkisen verkkonimen, joten IP-osoite,
    ``localhost``, mDNS:n ``.local`` ja käynnistäjän antama nimi kelpaavat.
    """
    try:
        name = (urlsplit("//" + header).hostname or "").lower()
    except ValueError:
        return False
    if not name:
        return False
    with contextlib.suppress(ValueError):
        ipaddress.ip_address(name)
        return True
    return (name == "localhost" or name.endswith((".localhost", ".local"))
            or name in {configured.lower(), socket.gethostname().lower()}
            or name in EXTRA_HOSTS)


def refused(method: str, path: str, headers: Mapping[str, str], configured: str) -> bool:
    """Torjutaanko pyyntö. ``headers``in avaimet pienellä, ``configured`` on ``--host``.

    Kolme reittiä sisään, kolme tarkistusta: vieras nimi (``Host``), vieras sivu
    joka kirjoittaa (``Origin``) ja vieras sivu joka vain linkittää. Viimeisellä,
    esimerkiksi kuvapyynnöllä, ei ole ``Origin``-otsaketta, mutta selain kertoo
    sen ``Sec-Fetch-Site``issä. Komentorivin asiakkaat eivät lähetä kumpaakaan.
    """
    asked = headers.get("host", "")
    if not own_host(asked, configured):
        return True
    origin = headers.get("origin")
    if origin is not None:
        try:
            if urlsplit(origin).netloc != asked:
                return True
        except ValueError:
            return True
    if headers.get("sec-fetch-site") in ("cross-site", "same-site"):
        # Linkki muualta saa avata sivun, mutta ei koskea rajapintaan.
        return not (method == "GET" and headers.get("sec-fetch-mode") == "navigate"
                    and not path.startswith("/api/"))
    return False
