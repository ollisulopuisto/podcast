"""ffmpegin ja ffprobin paikannus: haku on ``speechmix``in, virhe tämän sovelluksen.

Virhettä ei päästetä läpi sellaisenaan. ``speechmix.errors.MissingBinary`` on
myös ``FileNotFoundError``, ja ``nhsx/render.py`` merkitsee ``OSError``in
kohdalla leikkeen lukukelvottomaksi ja jatkaa: puuttuva ffmpeg olisi hiljainen
tyhjä miksaus eikä virhe.
"""

from __future__ import annotations

from speechmix import binaries as shared
from speechmix.errors import MissingBinary as SharedMissingBinary


class MissingBinary(RuntimeError):
    """ffmpeg puuttuu. Viesti kertoo mistä sen saa."""


def get_binary_path(name: str) -> str:
    """Suoritettavan polku: paketti, sovelluksen vierus, PATH."""
    try:
        return shared.get_binary_path(name)
    except SharedMissingBinary as exc:
        raise MissingBinary(
            f"{name} puuttuu. Asenna: brew install ffmpeg — tai käännä sovellus, "
            "jolloin binääri tulee mukana."
        ) from exc


def has_binary(name: str) -> bool:
    try:
        get_binary_path(name)
        return True
    except MissingBinary:
        return False
