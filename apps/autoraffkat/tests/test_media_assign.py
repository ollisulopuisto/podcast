"""Nimeäminen jo tuonnissa: mikin oma näyte, kameran kuva ja puhujaehdotus."""

import io
import shutil
import subprocess
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient

from autoraffkat import media_import
from autoraffkat.server.app import AppState, create_app

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg missing")


def test_the_sample_is_where_this_microphone_is_the_loudest():
    # Oma mikki kuuluu myös vuotona toisen puhuessa; näytteen pitää osua
    # kohtaan jossa omistaja puhuu eikä toinen.
    own = np.full(1000, -60.0)
    other = np.full(1000, -60.0)
    own[100:300] = -35.0      # vuotoa: toinen puhuu kovempaa
    other[100:300] = -15.0
    own[600:800] = -18.0      # omistaja puhuu
    other[600:800] = -40.0
    assert 590 <= media_import.solo_start(own, [other], 200) <= 610


def test_a_lone_microphone_samples_its_speech():
    own = np.full(1000, -60.0)
    own[700:900] = -20.0
    assert 690 <= media_import.solo_start(own, [], 200) <= 710


def _client():
    return TestClient(create_app(AppState(xml_path="")), base_url="http://localhost")


def test_only_inspected_files_are_sampled_or_thumbnailed(tmp_path):
    secret = tmp_path / "muu.wav"
    secret.write_bytes(b"x")
    client = _client()
    assert client.get("/api/media/sample", params={"path": str(secret)}).status_code == 400
    assert client.get("/api/media/thumb", params={"path": str(secret)}).status_code == 400


@needs_ffmpeg
def test_inspect_suggests_the_speaker_and_the_sample_is_that_microphone(tmp_path):
    mic = tmp_path / "Take 1-Nyman.wav"
    camera = tmp_path / "CAM 1.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "sine=frequency=550:duration=20", str(mic)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc=duration=4:size=320x180:rate=25", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=4", "-shortest", str(camera)], check=True)
    client = _client()
    found = client.post("/api/media/inspect", json={"paths": [str(camera), str(mic)]}).json()
    speakers = {s["name"]: s["speaker"] for s in found["sources"]}
    assert speakers == {"CAM 1": "", "Take 1-Nyman": "Nyman"}

    sample = client.get("/api/media/sample", params={"path": str(mic)})
    assert sample.status_code == 200
    assert sample.headers["content-type"] == "audio/wav"
    with wave.open(io.BytesIO(sample.content)) as clip:
        assert clip.getnchannels() == 1
        assert clip.getframerate() == 22050

    thumb = client.get("/api/media/thumb", params={"path": str(camera)})
    assert thumb.status_code == 200
    assert thumb.headers["content-type"] == "image/jpeg"
