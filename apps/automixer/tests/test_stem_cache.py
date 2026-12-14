"""Käsiteltyjen puheraitojen välimuisti.

Käyttäjä (2026-12-14): "if you just adjust the balance of one track or change one
track, then the rest could be still cached, right?" Ketju (liitännäinen, kuljettaja,
normalisointi) on miksauksen kallein osa, ja se ajetaan raidalle vain kun sen oma
syöte tai ketjun asetukset muuttuivat. Kaikki ketjun jälkeen (tasapainotus, pohjat,
masteroitu raita, ohjelmakatto, masterointi) ajetaan joka kerta.
"""

from __future__ import annotations

import json
import os

import numpy as np
import pytest
import soundfile as sf
from test_stems_folder import _folder, _with_mastered

from automixer import stem_cache, stems_mix
from speechmix import stems


@pytest.fixture
def cache(tmp_path, monkeypatch):
    where = tmp_path / "cache"
    monkeypatch.setenv("AUTOMIXER_CACHE_DIR", str(where))
    monkeypatch.setenv("AUTOMIXER_CACHE", "1")
    return where


@pytest.fixture
def processed(monkeypatch):
    """Raidat jotka kulkivat ketjun läpi tällä ajolla."""
    calls: list[str] = []
    real = stems.process_stem

    def spy(job, *args, **kwargs):
        calls.append(job["name"])
        return real(job, *args, **kwargs)

    monkeypatch.setattr(stems, "process_stem", spy)
    return calls


def _run(folder, out, **kwargs):
    result = stems_mix.mix_folder(str(folder), str(out), target_lufs=-16.0, **kwargs)
    audio, _ = sf.read(out, always_2d=True)
    return result, audio


def test_a_second_mix_takes_every_speech_track_from_the_cache(tmp_path, cache, processed):
    folder = _folder(tmp_path)
    first, a = _run(folder, tmp_path / "a.wav")
    assert sorted(processed) == ["P0", "P1"]
    processed.clear()
    second, b = _run(folder, tmp_path / "b.wav")
    assert processed == [], "the chain ran again although nothing changed"
    assert np.array_equal(a, b), "the cached mix differs from the processed one"
    assert second.gains == first.gains
    assert second.backoffs == first.backoffs
    assert second.notes == first.notes


def _quieter(path, factor=0.9):
    audio, rate = sf.read(path, dtype="float32")
    sf.write(path, audio * np.float32(factor), rate, subtype="PCM_24")


def test_a_changed_track_is_processed_again_and_the_others_are_not(
    tmp_path, cache, processed
):
    """Ilman ristivuodon poistoa (``--no-debleed``) raidan ketju lukee vain omaa
    stemiään ja oman puhujansa maskia."""
    folder = _folder(tmp_path)
    _run(folder, tmp_path / "a.wav", debleed=False)
    processed.clear()
    _quieter(folder / "Pääeditio – P1.wav")
    _run(folder, tmp_path / "b.wav", debleed=False)
    assert processed == ["P1"]


def test_with_debleed_a_changed_microphone_processes_the_others_too(
    tmp_path, cache, processed
):
    """Ristivuodon poisto vähentää muiden mikkien äänen, joten niiden muutos
    muuttaa tämänkin raidan tuloksen."""
    folder = _folder(tmp_path)
    _run(folder, tmp_path / "a.wav", debleed=True)
    processed.clear()
    _quieter(folder / "Pääeditio – P1.wav")
    _run(folder, tmp_path / "b.wav", debleed=True)
    assert sorted(processed) == ["P0", "P1"]


def test_balance_music_and_mastered_changes_take_the_speech_from_the_cache(
    tmp_path, cache, processed
):
    folder = _folder(tmp_path)
    _with_mastered(folder)
    _run(folder, tmp_path / "a.wav")
    processed.clear()
    _quieter(folder / "Pääeditio – musiikit MUSIC.wav", 0.5)
    _quieter(folder / "Pääeditio – klipit MASTERED.wav", 0.5)
    _run(folder, tmp_path / "b.wav", balance_speakers_max_db=1.0, bed_under_speech_db=-6.0)
    assert processed == []


def test_a_chain_setting_processes_every_track_again(tmp_path, cache, processed):
    folder = _folder(tmp_path)
    _run(folder, tmp_path / "a.wav")
    processed.clear()
    _run(folder, tmp_path / "b.wav", rider=False)
    assert sorted(processed) == ["P0", "P1"]


def test_without_the_cache_nothing_is_read_or_kept(tmp_path, cache, processed):
    folder = _folder(tmp_path)
    _run(folder, tmp_path / "a.wav", cache=False)
    _run(folder, tmp_path / "b.wav", cache=False)
    assert sorted(processed) == ["P0", "P0", "P1", "P1"]
    assert not cache.exists() or not any(cache.iterdir())


def test_the_environment_can_turn_the_cache_off(tmp_path, cache, processed, monkeypatch):
    monkeypatch.setenv("AUTOMIXER_CACHE", "0")
    folder = _folder(tmp_path)
    _run(folder, tmp_path / "a.wav")
    _run(folder, tmp_path / "b.wav")
    assert len(processed) == 4


def test_a_broken_entry_is_processed_again_not_trusted(tmp_path, cache, processed):
    folder = _folder(tmp_path)
    _run(folder, tmp_path / "a.wav")
    for entry in cache.iterdir():
        (entry / "meta.json").write_text("{", encoding="utf-8")
    processed.clear()
    _run(folder, tmp_path / "b.wav")
    assert sorted(processed) == ["P0", "P1"]


def test_the_cached_file_is_a_copy_the_balance_step_cannot_change(
    tmp_path, cache, processed
):
    """Tasapainotus skaalaa työhakemiston tiedoston paikallaan; välimuistin kappale ei
    saa muuttua sen mukana."""
    folder = _folder(tmp_path, gains=None)
    _run(folder, tmp_path / "a.wav")
    before = {e.name: (e / "audio.wav").read_bytes() for e in cache.iterdir()}
    _run(folder, tmp_path / "b.wav", balance_speakers_max_db=0.5)
    after = {e.name: (e / "audio.wav").read_bytes() for e in cache.iterdir()}
    assert before == after


def test_the_oldest_entries_go_when_the_cache_is_over_its_size(tmp_path, monkeypatch):
    where = tmp_path / "c"
    monkeypatch.setenv("AUTOMIXER_CACHE_DIR", str(where))
    for number in range(4):
        entry = where / f"k{number}"
        entry.mkdir(parents=True)
        (entry / "audio.wav").write_bytes(b"x" * 1000)
        (entry / "meta.json").write_text(json.dumps({"gain_db": 0.0}), encoding="utf-8")
        os.utime(entry / "meta.json", (1000 + number, 1000 + number))
    stem_cache.prune(limit=2500)
    assert sorted(e.name for e in where.iterdir()) == ["k2", "k3"]


def test_the_command_line_turns_the_cache_off(tmp_path, monkeypatch):
    from automixer import cli_mix

    seen = []
    monkeypatch.setattr(stems_mix, "mix", lambda *a, **k: seen.append(k.get("cache")))
    folder = _folder(tmp_path)
    for extra in ([], ["--no-cache"]):
        monkeypatch.setattr("sys.argv", ["automixer", str(folder), *extra])
        cli_mix.main()
    assert seen == [None, False]


def test_the_default_place_is_the_users_cache_folder(monkeypatch, tmp_path):
    monkeypatch.delenv("AUTOMIXER_CACHE_DIR", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    where = stem_cache.cache_dir()
    if os.uname().sysname == "Darwin":
        assert where == str(tmp_path / "Library" / "Caches" / "automixer" / "stems")
    else:
        assert where == str(tmp_path / "xdg" / "automixer" / "stems")



def _with_chunk(path, out, name: bytes, payload: bytes):
    """``path`` with one more chunk right after ``WAVE``, as kuulas writes ``bext``."""
    data = path.read_bytes()
    chunk = name + len(payload).to_bytes(4, "little") + payload
    body = data[12:]
    out.write_bytes(b"RIFF" + (4 + len(chunk) + len(body)).to_bytes(4, "little")
                    + b"WAVE" + chunk + body)


def test_the_key_hears_the_audio_not_the_export_time(tmp_path):
    """kuulas writes a ``bext`` chunk with the export's date and time into every
    stem, so the same audio exported twice differs in its bytes. The cache keys on
    the audio and its format only, or a second export would never hit."""
    rng = np.random.default_rng(3)
    audio = rng.normal(0, 0.1, 48000).astype(np.float32)
    plain = tmp_path / "plain.wav"
    sf.write(plain, audio, 48000, subtype="PCM_24")
    first, second = tmp_path / "a.wav", tmp_path / "b.wav"
    _with_chunk(plain, first, b"bext", b"2026-12-14 10:00:00".ljust(602, b"\0"))
    _with_chunk(plain, second, b"bext", b"2026-12-14 11:30:00".ljust(602, b"\0"))
    assert sf.read(first)[0].shape == audio.shape  # still a valid file
    assert stem_cache.audio_digest(first) == stem_cache.audio_digest(second)
    assert stem_cache.audio_digest(first) == stem_cache.audio_digest(plain)

    changed = tmp_path / "c.wav"
    audio[100] += 0.01
    sf.write(changed, audio, 48000, subtype="PCM_24")
    assert stem_cache.audio_digest(changed) != stem_cache.audio_digest(plain)

    other_rate = tmp_path / "d.wav"
    sf.write(other_rate, sf.read(plain, dtype="float32")[0], 44100, subtype="PCM_24")
    assert stem_cache.audio_digest(other_rate) != stem_cache.audio_digest(plain)


def test_a_new_export_of_the_same_audio_is_taken_from_the_cache(
    tmp_path, cache, processed
):
    folder = _folder(tmp_path)
    _run(folder, tmp_path / "a.wav")
    processed.clear()
    for name in ("Pääeditio – P0.wav", "Pääeditio – P1.wav"):
        path = folder / name
        source = tmp_path / "plain.wav"
        source.write_bytes(path.read_bytes())
        _with_chunk(source, path, b"bext", b"exported again".ljust(602, b"\0"))
    _run(folder, tmp_path / "b.wav")
    assert processed == []


def test_the_plugin_is_not_loaded_when_every_track_is_cached(
    tmp_path, cache, processed, monkeypatch
):
    """Varannon lataus vie sekunteja (dxRevive); välimuistista tuleva raita ei sitä
    tarvitse. Liitännäisen asetus on avaimessa: toinen arvo ajaa ketjun."""
    from speechmix import chain

    loads: list[dict] = []

    class _Pool:
        def close(self):
            pass

    def load_pool(path, params=None, count=1, state=None):
        loads.append(dict(params or {}))
        return _Pool()

    monkeypatch.setattr(chain, "load_pool", load_pool)
    monkeypatch.setattr(chain, "apply_plugin", lambda plugin, audio, rate: audio)
    # Synteettinen siniääni rajoittimen jälkeen näyttää viiveeltä; liitännäistä ei ole.
    monkeypatch.setattr(chain, "lag_samples", lambda *a, **k: 0)
    plugin = tmp_path / "Fake.vst3"
    plugin.mkdir()
    (plugin / "binary").write_bytes(b"v1")
    folder = _folder(tmp_path)
    options = {"plugin_path": str(plugin), "plugin_params": {"mix": 50.0}}
    _run(folder, tmp_path / "a.wav", **options)
    assert loads == [{"mix": 50.0}]
    loads.clear()
    processed.clear()
    _run(folder, tmp_path / "b.wav", **options)
    assert loads == [] and processed == []
    _run(folder, tmp_path / "c.wav", plugin_path=str(plugin), plugin_params={"mix": 60.0})
    assert loads == [{"mix": 60.0}] and sorted(processed) == ["P0", "P1"]
    loads.clear()
    processed.clear()
    (plugin / "binary").write_bytes(b"v2 updated")
    _run(folder, tmp_path / "d.wav", **options)
    assert sorted(processed) == ["P0", "P1"], "an updated plug-in was not noticed"
