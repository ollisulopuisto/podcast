#!/usr/bin/env python3
"""Paketoidun Podcast Magicin sisäänkäynti, sama syy kuin `nhsx_render_entry.py`:ssä.

PyInstaller ajaa annetun tiedoston irrallisena skriptinä. `__main__.py` käyttää
paketin sisäisiä tuonteja, joten sellaisenaan annettuna sovellus kaatui ennen
kuin mitään näkyi: «attempted relative import with no known parent package».
"""

from podcastmagic.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
