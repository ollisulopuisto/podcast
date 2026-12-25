"""Sovelluksen käynnistys ei tuo raskaita äänikirjastoja.

Ikkuna avautuu vasta kun palvelin on tuotu ja vastaa. ``scipy.signal`` tuli
mukaan ``speechmix.dsp``in moduulitason tuonnista (hiljaisuusmoduulin
esiasetukset lukevat ``speechmix.grid``iä), vaikka sitä tarvitaan vasta äänen
käsittelyssä: tuonti vei 2,3 s CPU-aikaa sen kanssa ja 0,75 s ilman
(M1 Max, 2026-12-25).

Ajo omassa prosessissaan: muiden testien tuonnit eivät vuoda ``sys.modules``iin.
"""

from __future__ import annotations

import json
import subprocess
import sys

#: Kirjastot joita ikkunan avaaminen ei tarvitse. Ne tuodaan kun ääntä käsitellään.
HEAVY = {"numba", "pedalboard", "scipy"}


def test_the_window_opens_without_the_signal_libraries():
    done = subprocess.run(
        [sys.executable, "-c",
         "import json, sys\nimport podcastmagic.__main__, podcastmagic.gui\n"
         "print(json.dumps(sorted({m.split('.')[0] for m in sys.modules})))"],
        capture_output=True, text=True, timeout=120, check=True,
    )
    assert HEAVY & set(json.loads(done.stdout.splitlines()[-1])) == set()
