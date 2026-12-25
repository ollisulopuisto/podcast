"""Tiedostojen ja hakemistojen valintaikkunoiden testit.

Käyttäjän ei tarvitse kirjoittaa polkuja käsin TUI:ssa:
valintaikkuna avaa Finderin (tai järjestelmän natiivin valitsimen) ja
palauttaa valitun polun.
"""

from __future__ import annotations

import subprocess

from colabtranscribe import picker


def test_has_native_picker_on_darwin(monkeypatch):
    monkeypatch.setattr("sys.platform", "darwin")
    monkeypatch.setattr(
        "shutil.which", lambda cmd: "/usr/bin/osascript" if cmd == "osascript" else None
    )
    assert picker.has_native_picker() is True


def test_has_native_picker_false_when_no_tool(monkeypatch):
    monkeypatch.setattr("sys.platform", "darwin")
    monkeypatch.setattr("shutil.which", lambda cmd: None)
    assert picker.has_native_picker() is False


def test_pick_folder_macos_success(monkeypatch, tmp_path):
    monkeypatch.setattr("sys.platform", "darwin")
    monkeypatch.setattr(picker, "_ensure_foreground", lambda: True)

    def fake_run(args, capture_output, text, timeout):
        class Result:
            returncode = 0
            stdout = f"{tmp_path}\n"
            stderr = ""

        return Result()

    monkeypatch.setattr(subprocess, "run", fake_run)
    chosen = picker.pick_folder(prompt="Valitse kansio")
    assert chosen == str(tmp_path)


def test_pick_folder_macos_user_cancel(monkeypatch):
    monkeypatch.setattr("sys.platform", "darwin")
    monkeypatch.setattr(picker, "_ensure_foreground", lambda: True)

    def fake_run(args, capture_output, text, timeout):
        class Result:
            returncode = 0
            stdout = ""  # -128 error catches and returns empty string
            stderr = ""

        return Result()

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert picker.pick_folder() is None


def test_pick_folder_resolves_symlinks_or_spaces(monkeypatch, tmp_path):
    target = tmp_path / "oma kansio"
    target.mkdir()
    monkeypatch.setattr("sys.platform", "darwin")
    monkeypatch.setattr(picker, "_ensure_foreground", lambda: True)

    def fake_run(args, capture_output, text, timeout):
        class Result:
            returncode = 0
            stdout = f"{target}/\n"
            stderr = ""

        return Result()

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert picker.pick_folder() == str(target)


def test_pick_file_macos_success(monkeypatch, tmp_path):
    target = tmp_path / "audio.wav"
    target.write_bytes(b"")
    monkeypatch.setattr("sys.platform", "darwin")
    monkeypatch.setattr(picker, "_ensure_foreground", lambda: True)

    def fake_run(args, capture_output, text, timeout):
        class Result:
            returncode = 0
            stdout = f"{target}\n"
            stderr = ""

        return Result()

    monkeypatch.setattr(subprocess, "run", fake_run)
    chosen = picker.pick_file(prompt="Valitse äänitiedosto")
    assert chosen == str(target)


def test_pick_file_macos_user_cancel(monkeypatch):
    monkeypatch.setattr("sys.platform", "darwin")
    monkeypatch.setattr(picker, "_ensure_foreground", lambda: True)

    def fake_run(args, capture_output, text, timeout):
        class Result:
            returncode = 0
            stdout = ""
            stderr = ""

        return Result()

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert picker.pick_file() is None


def test_pick_file_passes_type_clause_to_applescript(monkeypatch, tmp_path):
    recorded_script = []
    monkeypatch.setattr("sys.platform", "darwin")
    monkeypatch.setattr(picker, "_ensure_foreground", lambda: True)

    def fake_run(args, capture_output, text, timeout):
        recorded_script.append(args[2])
        class Result:
            returncode = 0
            stdout = f"{tmp_path}/audio.wav\n"
            stderr = ""

        return Result()

    monkeypatch.setattr(subprocess, "run", fake_run)
    picker.pick_file(file_types=[".wav", "mp3"])
    assert len(recorded_script) == 1
    assert 'of type {"wav", "mp3"}' in recorded_script[0]


def test_a_folder_name_cannot_end_the_applescript_string(monkeypatch, tmp_path):
    folder = tmp_path / 'Jakso "uusi" \\ 2'
    folder.mkdir()
    ran = []
    monkeypatch.setattr(picker, "_ensure_foreground", lambda: True)
    monkeypatch.setattr(picker, "_osascript", ran.append)
    picker._pick_macos(str(folder), 'Valitse "kansio"')
    picker._pick_file_macos(str(folder), 'Valitse "kansio"', (".nhsx",))
    assert len(ran) == 2
    for script in ran:
        assert 'Jakso \\"uusi\\" \\\\ 2"' in script
        assert 'prompt "Valitse \\"kansio\\""' in script


def test_a_folder_name_cannot_end_the_powershell_string(monkeypatch, tmp_path):
    """PowerShell pitää myös kaarevia lainausmerkkejä merkkijonon loppuna."""
    folder = tmp_path / "Olli’s ‘uusi’ jakso"
    folder.mkdir()
    ran = []
    monkeypatch.setattr(picker.shutil, "which", lambda _name: "powershell")
    monkeypatch.setattr(
        picker.subprocess, "run",
        lambda cmd, **_kw: ran.append(cmd[-1]) or subprocess.CompletedProcess(cmd, 0, "", ""))
    picker._pick_windows(str(folder))
    picker._pick_file_windows(str(folder))
    assert len(ran) == 2
    for script in ran:
        assert "Olli’’s ‘‘uusi’’ jakso" in script
