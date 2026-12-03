"""Reaktiomittauksen seuranta alkaa myös ilman painikkeen painallusta."""
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="node missing")
def test_video_measurement_is_watched_when_it_starts_without_the_button():
    here = Path(__file__).parent
    app = here.parent / "src/autoraffkat/server/static/app.js"
    done = subprocess.run(
        ["node", str(here / "ui_video_poll.js"), str(app)],
        capture_output=True, text=True, timeout=30,
    )
    assert done.returncode == 0, done.stderr or done.stdout
    assert "video poll ok" in done.stdout
