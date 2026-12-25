"""Paikallinen palvelin vastaa vain omalle sivulleen.

Rajapinta avaa ja kirjoittaa tiedostoja koneella. Ilman tarkistusta selaimessa
auki oleva vieras sivu voisi yrittää sitä (DNS-uudelleensidonta, vieraan
originin POST).
"""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from autoraffkat.server import app as server
from speechmix import localweb

SRC = Path(__file__).resolve().parents[1] / "src" / "autoraffkat"


def client(base="http://127.0.0.1:8731", **kwargs):
    return TestClient(server.create_app(server.AppState(xml_path=None), **kwargs),
                      base_url=base)


@pytest.mark.parametrize(
    "base",
    ["http://127.0.0.1:8731", "http://localhost:8731",
     "http://192.168.1.20:8731", "http://mac-studio.local:8731"],
)
def test_the_apps_own_addresses_are_served(base):
    assert client(base).get("/api/state").status_code == 200


def test_ipv6_loopback_counts_as_its_own_address():
    # TestClient ei osaa IPv6-osoitetta base_url:ssä, joten suoraan.
    assert localweb.own_host("[::1]:8731", "127.0.0.1")
    assert not localweb.own_host("", "127.0.0.1")
    assert not localweb.own_host("testserver.example", "127.0.0.1")


def test_a_foreign_name_pointing_here_is_refused():
    assert client("http://evil.example:8731").get("/api/state").status_code == 403


def test_a_name_given_with_host_is_served():
    served = client("http://studio.tailnet.ts.net:8731", host="studio.tailnet.ts.net")
    assert served.get("/api/state").status_code == 200


def test_the_apps_page_may_write():
    done = client().post("/api/language", json={"language": "en"},
                         headers={"origin": "http://127.0.0.1:8731"})
    assert done.status_code == 200


def test_a_client_that_is_not_a_browser_may_write():
    assert client().post("/api/language", json={"language": "en"}).status_code == 200


@pytest.mark.parametrize(
    "origin", ["https://evil.example", "http://127.0.0.1:9999", "null"])
def test_another_origin_may_not_write(origin):
    done = client().post("/api/render/stop", headers={"origin": origin})
    assert done.status_code == 403


def test_the_command_line_and_the_window_pass_their_own_address():
    assert 'base_url="http://localhost"' in (SRC / "cli_edit.py").read_text()
    assert "create_app(state, host=args.host)" in (SRC / "__main__.py").read_text()
    assert "create_app(state, host=self.host)" in (SRC / "gui.py").read_text() or \
        "host=host" in (SRC / "gui.py").read_text()


@pytest.mark.parametrize("path", ["/", "/trailer", "/static/app.js", "/api/state", "/none"])
def test_every_answer_carries_the_content_policy(path):
    answer = client().get(path)
    for name, value in localweb.RESPONSE_HEADERS.items():
        assert answer.headers[name] == value


def test_the_pages_have_no_inline_script():
    # Sisältökäytäntö estää ne, ja sivu jäisi hiljaa tyhjäksi.
    for page in (SRC / "server" / "static").glob("*.html"):
        html = page.read_text(encoding="utf-8")
        assert not re.search(r"<script(?![^>]*\bsrc=)", html), page.name
        assert not re.search(r"<[^>]+\son[a-z]+\s*=", html), page.name
