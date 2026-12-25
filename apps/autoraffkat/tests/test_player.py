"""Esikatselusoitin: laaja kuva ohjelman ajassa, alku- ja loppumerkit toistopäästä.

Ensimmäinen versio soittaa laajan kuvan lähdetiedostoa suoraan: palvelin kertoo
mitkä tiedoston kohdat vastaavat mitäkin ohjelman aikaa (``/api/player``), ja
selain hakee tiedostoa osissa (HTTP Range, ``/api/player/media/{key}``).
Merkkien asettaminen aikajanaa napsauttamalla oli käyttäjän sanoin mahdotonta
(2026-12-18): 1 h 37 min ohjelmassa napsautus on sekuntien levyinen.
"""

from __future__ import annotations

import re
import time
from fractions import Fraction
from pathlib import Path

from fastapi.testclient import TestClient

from autoraffkat.server.app import AppState, create_app

STATIC = Path(__file__).resolve().parents[1] / "src" / "autoraffkat" / "server" / "static"


def _ready(state):
    for _ in range(600):
        if state.progress.get("ready"):
            return
        time.sleep(0.05)
    raise AssertionError("analyysi ei valmistunut")


def _client(scratch_xml, wide=True):
    state = AppState(xml_path=str(scratch_xml("multicam.fcpxml")))
    state.load()
    _ready(state)
    client = TestClient(create_app(state))
    tracks = client.get("/api/v1/project/inspect").json()["tracks"]
    mics = [t for t in tracks if t["has_audio"] and not t["has_video"]]
    cams = [t for t in tracks if t["has_video"]]
    payload = {"tracks": {
        mics[0]["key"]: {"role": "mic", "speaker": "Host"},
        mics[1]["key"]: {"role": "mic", "speaker": "Guest"},
        cams[0]["key"]: {"role": "shot", "covers": ["Host"], "context": False},
        cams[1]["key"]: {"role": "shot", "covers": ["Guest"] if not wide else [],
                         "context": wide},
    }}
    assert client.post("/api/v1/project/settings", json=payload).status_code == 200
    return state, client, cams[1]["key"]


def test_the_player_follows_the_wide_shot_through_its_parts(scratch_xml):
    state, client, wide = _client(scratch_xml)
    res = client.get("/api/player")
    assert res.status_code == 200
    data = res.json()
    assert data["track"] == wide
    segments = data["segments"]
    assert segments, "laajalla kuvalla ei ole yhtään palaa"
    media = state.timeline.media_by_key()
    for seg in segments:
        assert seg["start"] < seg["end"]
        item = media[seg["media"]]
        assert item.has_video
        # Palan alku ohjelmassa on tiedoston tässä kohdassa.
        expected = float(item.file_time_at(Fraction(seg["start"])))
        assert abs(seg["file"] - expected) < 1e-6
    starts = [seg["start"] for seg in segments]
    assert starts == sorted(starts)


def test_without_a_wide_shot_the_player_says_what_to_do(scratch_xml):
    _, client, _ = _client(scratch_xml, wide=False)
    res = client.get("/api/player")
    assert res.status_code == 404
    assert "wide" in res.json()["detail"].lower() or "laaja" in res.json()["detail"].lower()


def test_the_media_is_served_in_ranges_so_the_browser_can_seek(scratch_xml):
    _, client, _ = _client(scratch_xml)
    seg = client.get("/api/player").json()["segments"][0]
    url = f"/api/player/media/{seg['media']}"
    whole = client.get(url)
    assert whole.status_code == 200 and whole.headers["accept-ranges"] == "bytes"
    part = client.get(url, headers={"Range": "bytes=0-9"})
    assert part.status_code == 206 and len(part.content) == 10


def test_only_timeline_video_is_served(scratch_xml):
    state, client, _ = _client(scratch_xml)
    assert client.get("/api/player/media/nonexistent").status_code == 404
    audio_only = next(m.key for m in state.timeline.media if not m.has_video)
    assert client.get(f"/api/player/media/{audio_only}").status_code == 404


def test_a_project_cannot_pass_another_file_off_as_a_camera(scratch_xml, tmp_path):
    # hasVideo tulee XML:stä. Pääte ei riitä (linkki), eikä ffprobe yksin: se
    # lukee .txt:n ANSI-videona.
    state, client, _ = _client(scratch_xml)
    key = client.get("/api/player").json()["segments"][0]["media"]
    item = state.timeline.media_by_key()[key]
    secret = tmp_path / "secret.txt"
    secret.write_text("salaisuus")
    linked = tmp_path / "camera.mov"
    linked.symlink_to(secret)
    for path in (secret, linked):
        item.path = str(path)
        assert client.get(f"/api/player/media/{key}").status_code == 404, path.name


# --- sivu -------------------------------------------------------------------------


def test_the_page_has_a_player_above_the_timeline_and_loads_its_script():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="player"' in html and "<video" in html[html.index('id="player"') - 200:]
    assert html.index('id="player"') < html.index('id="bar"')
    assert html.index("/static/app.js") < html.index("/static/player.js")


def test_timeline_clicks_move_the_playhead_and_the_buttons_mark_at_it():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    click = js[js.index("$('bar').addEventListener('click'"):]
    click = click[:click.index("});")]
    assert "seekPlayer(at)" in click and "setProgramMark" not in click
    assert "$('mark-in').addEventListener('click', () => markAtPlayhead('in'))" in js
    assert "$('mark-out').addEventListener('click', () => markAtPlayhead('out'))" in js


def test_the_keys_play_mark_and_step():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    table = js[js.index("const SHORTCUTS = ["):js.index("const SHORTCUT_GROUPS")]
    for key, call in ((" ", "togglePlay()"), ("i", "markAtPlayhead('in')"),
                      ("o", "markAtPlayhead('out')"), ("j", "shuttle(-1)"),
                      ("k", "shuttle(0)"), ("l", "shuttle(1)")):
        row = re.search(r"\{ id: '\w+'[^{}]*combos: \[\{ key: '%s' \}\][^}]*%s"
                        % (re.escape(key), re.escape(call)), table, re.S)
        assert row, (key, call)
    assert "stepFrames(-1)" in table and "stepFrames(1)" in table
    assert "stepSeconds(-1)" in table and "stepSeconds(1)" in table


def test_the_player_maps_programme_time_to_file_time():
    js = (STATIC / "player.js").read_text(encoding="utf-8")
    assert "seg.file + (at - seg.start)" in js
    assert "seg.start + (video.currentTime - seg.file)" in js


def test_pausing_a_real_video_calls_its_pause_once(tmp_path):
    """pauseVideo kutsui itseään (tekstikorvauksen jälki) ja kaatui pinon
    ylivuotoon: tauko, K ja ruutuaskel eivät toimineet oikeassa selaimessa
    (headless Chrome, 2026-12-19). Vale-DOMin videossa ei ollut pause-metodia,
    joten savutesti ei nähnyt sitä."""
    import shutil
    import subprocess

    import pytest

    if shutil.which("node") is None:
        pytest.skip("node puuttuu")
    js = (STATIC / "player.js").read_text(encoding="utf-8")
    body = js[js.index("function pauseVideo"):js.index("function playVideo")]
    script = tmp_path / "pause.js"
    script.write_text(body + """
let calls = 0;
pauseVideo({ pause() { calls += 1; } });
if (calls !== 1) { throw new Error('pause calls: ' + calls); }
console.log('ok');
""", encoding="utf-8")
    done = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0 and done.stdout.strip() == "ok", done.stderr[-500:]

