"""Puhujan nimi mikkitiedoston nimestä."""

from pathlib import Path

import pytest

from autoraffkat.server.app import speaker_from_name

STATIC = Path(__file__).resolve().parents[1] / "src" / "autoraffkat" / "server" / "static"


@pytest.mark.parametrize(
    ("track", "speaker"),
    [
        # pp 60: ensimmäinen sana oli äänittimen «Take», ja molemmat mikit
        # saivat saman nimen — kameroille jäi yksi valittava henkilö.
        ("Take 1-Nyman", "Nyman"),
        ("Take 1-Wancke", "Wancke"),
        ("nyman Track2-Combo 2", "Nyman"),
        ("wancke Track1-Combo 1", "Wancke"),
        ("host a Track1", "Host"),
        ("Peter", "Peter"),
        ("ZOOM0001_Tr2", ""),
        ("MIC_A", ""),
        # Raidan nimi voi olla tiedostonimi: pääte ei ole puhuja.
        ("MIC_A.wav", ""),
        ("Take 1-Nyman.WAV", "Nyman"),
        ("Take 3", ""),
    ],
)
def test_the_speaker_is_the_first_word_that_is_not_the_recorders(track, speaker):
    assert speaker_from_name(track) == speaker


def test_the_themes_say_so_to_the_browser():
    # Ilman tätä WebKit piirsi valkoisen vierityspalkin tummaan tarkastimeen.
    # Nyt teemoja on kaksi ja ne seuraavat järjestelmää (Selkeä): selain saa
    # kertoa molemmat, jotta lomakekentät ja vierityspalkit seuraavat mukana.
    assert "color-scheme: light dark;" in (STATIC / "style.css").read_text(encoding="utf-8")
