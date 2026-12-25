"""Binäärien (ffprobe) polun haku.

Sääntö on ``speechmix.binaries``issa: paketti, sovelluksen vierus, PATH.
Tässä on vain se mitä muistikirja tarvitsee lisäksi, ympäristömuuttuja.
"""

from __future__ import annotations

import os

from speechmix import binaries
from speechmix.errors import MissingBinary as MissingBinary


def get_binary_path(name: str) -> str:
    """``FFPROBE_PATH``in tapainen muuttuja, muuten yhteinen haku.

    Nostaa ``MissingBinary``n jos binääriä ei ole missään.
    """
    path = os.environ.get(f"{name.upper()}_PATH", "")
    if path and os.path.isfile(path) and os.access(path, os.X_OK):
        return path
    return binaries.get_binary_path(name)
