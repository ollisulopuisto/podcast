"""Seuranta ei piirrä äänipaneelia uudestaan kesken kentän käytön."""
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="node missing")
def test_polls_do_not_rebuild_the_audio_panel_while_it_has_focus():
    here = Path(__file__).parent
    app = here.parent / "src/autoraffkat/server/static/app.js"
    done = subprocess.run(
        ["node", str(here / "ui_audio_poll.js"), str(app)],
        capture_output=True, text=True, timeout=30,
    )
    assert done.returncode == 0, done.stderr or done.stdout
    assert "audio poll ok" in done.stdout
