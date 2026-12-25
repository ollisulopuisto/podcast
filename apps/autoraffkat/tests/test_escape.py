"""Leikkauslistan puhujanimet eivät saa rikkoa innerHTML-merkkausta."""
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="node missing")
def test_names_from_a_project_stay_text_in_the_cut_list_and_legend():
    here = Path(__file__).parent
    app = here.parent / "src/autoraffkat/server/static/app.js"
    done = subprocess.run(
        ["node", str(here / "ui_escape.js"), str(app)],
        capture_output=True, text=True, timeout=30,
    )
    assert done.returncode == 0, done.stderr or done.stdout
    assert "inert text" in done.stdout


@pytest.mark.skipif(shutil.which("node") is None, reason="node missing")
def test_media_sync_poll_retries_error_responses():
    """/api/state:n virhevastaus ilman media_sync-tilaa ei saa katkaista
    arvioinnin seurantaa."""
    here = Path(__file__).parent
    app = here.parent / "src/autoraffkat/server/static/app.js"
    done = subprocess.run(
        ["node", str(here / "ui_media_poll.js"), str(app)],
        capture_output=True, text=True, timeout=30,
    )
    assert done.returncode == 0, done.stderr or done.stdout
    assert "error responses are retried" in done.stdout


@pytest.mark.skipif(shutil.which("node") is None, reason="node missing")
def test_package_paths_use_native_pickers():
    """Paketin tiedostopolut valitaan ikkunalla eikä kirjoiteta, ja puuttuva
    Tekstitys näkyy Generoitu teksti -valinnassa."""
    here = Path(__file__).parent
    app = here.parent / "src/autoraffkat/server/static/app.js"
    done = subprocess.run(
        ["node", str(here / "ui_package_picker.js"), str(app)],
        capture_output=True, text=True, timeout=30,
    )
    assert done.returncode == 0, done.stderr or done.stdout
    assert "native file pickers" in done.stdout
