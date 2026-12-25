"""Kuka saa puhua sovelluksen paikalliselle palvelimelle."""

import pytest

from speechmix import localweb

HERE = "127.0.0.1:8731"


@pytest.mark.parametrize("host", [
    HERE, "localhost:8731", "[::1]:8731", "192.168.1.20:8731", "studio.local:8731",
    "render-mac:8731",
])
def test_own_names_are_accepted(host):
    assert not localweb.refused("GET", "/api/state", {"host": host}, "render-mac")


@pytest.mark.parametrize("host", ["evil.example:8731", "127.0.0.1.evil.example", "", "[x"])
def test_a_foreign_or_missing_host_is_refused(host):
    # Nimen uudelleensidonta: selain luulee vierasta sivua omaksemme.
    assert localweb.refused("GET", "/api/state", {"host": host}, "127.0.0.1")


@pytest.mark.parametrize("origin", [
    "https://evil.example", "http://localhost:3000", "null", "http://[x"])
@pytest.mark.parametrize("method", ["GET", "POST"])
def test_another_origin_is_refused(method, origin):
    headers = {"host": HERE, "origin": origin}
    assert localweb.refused(method, "/api/state", headers, "127.0.0.1")


def test_the_own_page_may_write():
    headers = {"host": HERE, "origin": f"http://{HERE}", "sec-fetch-site": "same-origin"}
    assert not localweb.refused("POST", "/api/state", headers, "127.0.0.1")


@pytest.mark.parametrize("site", ["cross-site", "same-site"])
@pytest.mark.parametrize("mode", ["no-cors", "navigate"])
def test_another_page_cannot_link_to_the_api(site, mode):
    # Kuva- tai linkkipyynnöllä ei ole Origin-otsaketta. Toinen portti samalla
    # koneella on selaimelle «same-site».
    headers = {"host": HERE, "sec-fetch-site": site, "sec-fetch-mode": mode}
    assert localweb.refused("GET", "/api/plugin-params", headers, "127.0.0.1")


def test_a_link_may_open_the_front_page():
    headers = {"host": HERE, "sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate"}
    assert not localweb.refused("GET", "/", headers, "127.0.0.1")
    assert localweb.refused("POST", "/", headers, "127.0.0.1")


@pytest.mark.parametrize("site", [None, "none", "same-origin"])
def test_scripts_and_typed_addresses_pass(site):
    headers = {"host": HERE, **({"sec-fetch-site": site} if site else {})}
    assert not localweb.refused("GET", "/api/state", headers, "127.0.0.1")


def test_the_page_may_run_and_reach_only_its_own_server():
    policy = dict(
        part.strip().split(" ", 1)
        for part in localweb.RESPONSE_HEADERS["Content-Security-Policy"].split(";"))
    assert policy["default-src"] == "'self'"
    assert policy["connect-src"] == "'self'"
    assert policy["frame-ancestors"] == "'none'"
    # pywebview ajaa omat kutsunsa evalilla, joten se jää; upotettu skripti ja
    # onerror-käsittelijä eivät aja.
    assert policy["script-src"].split() == ["'self'", "'unsafe-eval'"]
    assert localweb.RESPONSE_HEADERS["X-Content-Type-Options"] == "nosniff"
